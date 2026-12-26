"""The two endpoints the organisers' automated tests call. Keep their shape exactly."""

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import select

from app.config import get_settings
from app.models import ChatMessage, Conversation, Ndr, Tenant
from app.security import fingerprint
from app.tms.client import TmsClient, TmsRejected, TmsUnavailable
from app.tms.ingest import save_ndrs
from app.tms.limiter import RateLimiter
from app.tms.registry import get_or_create_tenant


def require_enabled() -> None:
    if not get_settings().eval_hooks_enabled:
        raise HTTPException(404)


router = APIRouter(prefix="/api/eval", dependencies=[Depends(require_enabled)])


class StartRequest(BaseModel):
    awb: str = Field(pattern=r"^[A-Za-z0-9_-]{4,40}$")
    tms_api_key: SecretStr


class TextRequest(BaseModel):
    text: str


@router.post("/conversations")
async def start(body: StartRequest, request: Request) -> dict:
    state = request.app.state
    key = body.tms_api_key.get_secret_value()
    async with state.sessions() as session:
        tenant = await session.scalar(
            select(Tenant).where(Tenant.key_fingerprint == fingerprint(key))
        )
    # An unknown key is saved only after the TMS accepts it.
    client = (
        state.registry.client_for(tenant) if tenant else TmsClient(state.http, key, RateLimiter())
    )
    try:
        events = await client.find_ndrs(body.awb)
    except TmsRejected as exc:
        raise HTTPException(401 if exc.status == 401 else 502, f"TMS: {exc.code}") from None
    except (TmsUnavailable, httpx.HTTPError):
        raise HTTPException(503, "The TMS is not responding") from None
    if not events:
        raise HTTPException(404, "No NDR for this shipment")

    async with state.sessions.begin() as session:
        tenant = await get_or_create_tenant(session, key)
    await save_ndrs(state.sessions, tenant.id, events, found_by="request")
    async with state.sessions() as session:
        ndr = await session.scalar(
            select(Ndr)
            .where(Ndr.tenant_id == tenant.id, Ndr.awb == body.awb)
            .order_by(Ndr.attempted_at.desc())
            .limit(1)
        )
    if ndr is None:
        raise HTTPException(502, "The TMS sent an NDR we could not read")
    chat = await state.agent.start(ndr, "eval")
    async with state.sessions() as session:
        texts = await session.scalars(
            select(ChatMessage.text)
            .where(ChatMessage.conversation_id == chat.id, ChatMessage.sender != "customer")
            .order_by(ChatMessage.id)
        )
        return {"conversation_id": chat.id, "messages": [{"text": t} for t in texts]}


@router.post("/conversations/{conversation_id}/messages")
async def message(conversation_id: str, body: TextRequest, request: Request) -> dict:
    state = request.app.state
    async with state.sessions() as session:
        if await session.get(Conversation, conversation_id) is None:
            raise HTTPException(404, "No such conversation")
    replies = await state.agent.receive(conversation_id, body.text)
    return {"messages": [{"text": t} for t in replies]}
