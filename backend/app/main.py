import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app import webhooks
from app.config import get_settings
from app.db import SessionLocal, engine
from app.tms.registry import TmsRegistry, get_or_create_tenant
from app.worker import run_worker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    async with httpx.AsyncClient(base_url=settings.tms_base_url, timeout=30) as http:
        app.state.sessions = SessionLocal
        app.state.registry = TmsRegistry(http)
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


# The Docker image contains the built React app. In development, Vite serves it.
if STATIC_DIR.is_dir():
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="frontend")
