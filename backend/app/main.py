import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app import chat, console, desk, eval_hooks, webhooks
from app.agent.llm import Reader, build_models
from app.agent.service import Agent
from app.config import get_settings
from app.db import SessionLocal, engine
from app.safety import protect_logs
from app.tms.registry import TmsRegistry, get_or_create_tenant
from app.webhooks import Inbox
from app.worker import run_worker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
protect_logs()
log = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    async with httpx.AsyncClient(base_url=settings.tms_base_url, timeout=30) as http:
        app.state.http = http
        app.state.sessions = SessionLocal
        app.state.registry = TmsRegistry(http)
        models = build_models(
            settings.groq_api_key.get_secret_value(), settings.gemini_api_key.get_secret_value()
        )
        if not models:
            log.warning("No AI key is set; unclear messages will go to a person")
        app.state.agent = Agent(
            SessionLocal, app.state.registry, Reader(http, models) if models else None
        )
        app.state.inbox = Inbox(SessionLocal)
        app.state.poll_client = None
        app.state.poll_tenant_id = 0

        if api_key := settings.tms_api_key.get_secret_value():
            async with SessionLocal.begin() as session:
                tenant = await get_or_create_tenant(session, api_key)
            app.state.poll_client = app.state.registry.client_for(tenant)
            app.state.poll_tenant_id = tenant.id
        else:
            log.warning("TMS_API_KEY is not set, so no NDRs will be loaded")

        worker = None
        if settings.worker_enabled:
            worker = asyncio.create_task(
                run_worker(
                    engine,
                    SessionLocal,
                    app.state.registry,
                    app.state.poll_client,
                    app.state.poll_tenant_id,
                    app.state.agent,
                    app.state.inbox,
                )
            )
        yield
        if worker:
            worker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await worker
    await engine.dispose()


app = FastAPI(title="Dellivery NDR rescue", lifespan=lifespan)
app.include_router(webhooks.router)
app.include_router(eval_hooks.router)
app.include_router(chat.router)
app.include_router(desk.router)
app.include_router(console.router)

PAGE_POLICY = "default-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"


@app.middleware("http")
async def add_security_headers(request: Request, call_next) -> Response:
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"  # chat links must not leak to other sites
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    if request.url.path not in ("/docs", "/redoc"):  # these load their scripts from elsewhere
        response.headers["Content-Security-Policy"] = PAGE_POLICY
    return response


@app.head("/health", include_in_schema=False)  # some uptime monitors ask this way
@app.get("/health")
async def health(response: Response) -> dict[str, str]:
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except (SQLAlchemyError, OSError):
        log.exception("Health check could not reach the database")
        response.status_code = 503
        return {"status": "error", "database": "unavailable"}
    return {"status": "ok", "database": "ok"}


@app.get("/console", include_in_schema=False)
@app.get("/c/{token}", include_in_schema=False)
async def react_page() -> FileResponse:
    """Both open the React app, which reads the URL to choose the page."""
    if not (STATIC_DIR / "index.html").is_file():
        raise HTTPException(404)
    return FileResponse(STATIC_DIR / "index.html")


# The Docker image contains the built React app. In development, Vite serves it.
if STATIC_DIR.is_dir():
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="frontend")
