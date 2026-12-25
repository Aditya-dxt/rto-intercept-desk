from __future__ import annotations

import asyncio
import contextlib
import time
from collections import defaultdict, deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.agent.llm import LLMClient, build_llm_client
from app.api.brands import router as brands_router
from app.api.chat import router as chat_router
from app.api.eval_hooks import router as eval_router
from app.api.ops import router as ops_router
from app.api.ops_events import OpsEventBus
from app.api.webhooks import router as webhooks_router
from app.clock import Clock, default_clock
from app.config import Settings, get_settings
from app.db.session import create_engine_and_sessionmaker
from app.security import FieldCipher, install_log_masking
from app.tms.client import TMSClient
from app.tms.outbox import ShipmentLockRegistry, sweep_pending_outbox
from app.tms.poller import poll_ndr_pages
from app.tms.ratelimit import BucketRegistry
from app.tms.retry import RetryPolicy


def create_app(
    *,
    settings: Settings | None = None,
    engine: AsyncEngine | None = None,
    session_maker: async_sessionmaker[AsyncSession] | None = None,
    tms_client: TMSClient | None = None,
    llm_client: LLMClient | None = None,
    clock: Clock = default_clock,
    enable_background_worker: bool = True,
) -> FastAPI:
    install_log_masking()
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        owns_engine = engine is None or session_maker is None
        db_engine, db_sm = (
            (engine, session_maker)
            if (engine is not None and session_maker is not None)
            else create_engine_and_sessionmaker(cfg.database_url)
        )
        owns_tms = tms_client is None
        buckets = BucketRegistry(capacity_rpm=cfg.tms_rpm_limit)
        client = tms_client or TMSClient(
            base_url=cfg.tms_base_url,
            buckets=buckets,
            retry_policy=RetryPolicy(max_attempts=cfg.tms_max_retries),
            timeout_seconds=cfg.tms_timeout_seconds,
            clock=clock,
            chaos_enabled=cfg.chaos_enabled,
        )
        cipher = FieldCipher(cfg.app_encryption_key)
        locks = ShipmentLockRegistry()
        llm = llm_client or build_llm_client(cfg)

        app.state.settings = cfg
        app.state.engine = db_engine
        app.state.session_maker = db_sm
        app.state.tms_client = client
        app.state.buckets = client.buckets
        app.state.cipher = cipher
        app.state.shipment_locks = locks
        app.state.llm_client = llm
        app.state.clock = clock
        app.state.shadow_mode = cfg.shadow_mode
        app.state.chaos_enabled = cfg.chaos_enabled
        app.state.ops_bus = OpsEventBus()

        worker_task: asyncio.Task[None] | None = None

        async def _background_loop() -> None:
            with contextlib.suppress(Exception):
                await sweep_pending_outbox(
                    db_sm,
                    client,
                    cipher=cipher,
                    locks=locks,
                    clock=clock,
                    fallback_api_key=cfg.tms_api_key,
                )
            while True:
                if cfg.tms_api_key:
                    with contextlib.suppress(Exception):
                        await poll_ndr_pages(
                            db_sm,
                            client,
                            api_key=cfg.tms_api_key,
                            cipher=cipher,
                            clock=clock,
                            max_pages_per_tick=2,
                        )
                await asyncio.sleep(max(5, cfg.poll_interval_seconds))

        if enable_background_worker:
            worker_task = asyncio.create_task(_background_loop())

        try:
            yield
        finally:
            if worker_task is not None:
                worker_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await worker_task
            if owns_tms:
                await client.close()
            if owns_engine:
                await db_engine.dispose()

    app = FastAPI(title="Rescue Desk — NDR recovery for Dellivery", lifespan=lifespan)
    chat_ip_hits: dict[str, deque[float]] = defaultdict(deque)
    max_body_bytes = 65_536

    @app.middleware("http")
    async def security_and_limits_middleware(request: Request, call_next: object) -> Response:
        content_len = request.headers.get("content-length")
        if content_len and content_len.isdigit() and int(content_len) > max_body_bytes:
            return JSONResponse(status_code=413, content={"detail": "Request body too large"})

        if request.url.path.startswith("/api/chat/"):
            ip = request.client.host if request.client else "unknown"
            now_ts = time.monotonic()
            q = chat_ip_hits[ip]
            while q and now_ts - q[0] > 60.0:
                q.popleft()
            if len(q) >= 60:
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Chat rate limit exceeded; retry shortly"},
                    headers={"Retry-After": "10"},
                )
            q.append(now_ts)

        resp: Response = await call_next(request)  # type: ignore[operator]
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return resp

    app.include_router(webhooks_router)
    app.include_router(eval_router)
    app.include_router(ops_router)
    app.include_router(chat_router)
    app.include_router(brands_router)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz(request: Request) -> JSONResponse:
        try:
            async with request.app.state.session_maker() as session:
                await session.execute(text("SELECT 1"))
        except Exception as exc:
            return JSONResponse(
                status_code=503,
                content={"status": "not_ready", "detail": str(exc)},
            )
        return JSONResponse(status_code=200, content={"status": "ready"})

    dist_dir = Path("console/dist")
    if dist_dir.is_dir() and (dist_dir / "index.html").is_file():
        assets_dir = dist_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="console-assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_console(full_path: str) -> FileResponse:
            if full_path.startswith("api/"):
                return JSONResponse(  # type: ignore[return-value]
                    status_code=404, content={"detail": "Not found"}
                )
            candidate = dist_dir / full_path
            if full_path and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(dist_dir / "index.html")

    return app


app = create_app()
