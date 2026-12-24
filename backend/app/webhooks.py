"""TMS webhooks: a hint to fetch an NDR sooner. Polling still finds everything."""

import logging
import re
from typing import Any

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request

from app.security import is_webhook_token
from app.tms.client import TmsError
from app.tms.ingest import load_one

log = logging.getLogger(__name__)
router = APIRouter()

MAX_BODY = 64 * 1024
AWB = re.compile(r"[A-Za-z0-9]{4,40}")


def find_awb(value: Any) -> str | None:
    """The TMS does not document its webhook format, so look for `awb` at any level."""
    waiting = [value]
    while waiting:
        item = waiting.pop()
        if isinstance(item, dict):
            awb = item.get("awb")
            if isinstance(awb, str) and AWB.fullmatch(awb):
                return awb
            waiting.extend(item.values())
        elif isinstance(item, list):
            waiting.extend(item)
    return None


@router.post("/api/webhooks/tms/{token}", status_code=202)
async def receive(token: str, request: Request, background: BackgroundTasks) -> dict[str, bool]:
    if not is_webhook_token(token) or request.app.state.poll_client is None:
        raise HTTPException(404)
    body = await request.body()
    if len(body) > MAX_BODY:
        raise HTTPException(413)
    try:
        awb = find_awb(await request.json())
    except (ValueError, RecursionError):
        raise HTTPException(400, "Body must be JSON") from None
    if awb:
        background.add_task(_fetch, request.app.state, awb)
    return {"accepted": awb is not None}


async def _fetch(state: Any, awb: str) -> None:
    try:
        await load_one(state.sessions, state.poll_client, state.poll_tenant_id, awb)
    except TmsError:
        log.warning("Could not fetch %s after a webhook; polling will find it", awb)
