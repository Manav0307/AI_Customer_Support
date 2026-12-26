"""The WhatsApp-style web chat: what a customer sees through their private link."""

from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.agent.service import WITH_HUMAN
from app.agent.suggestions import suggest
from app.config import get_settings
from app.models import ChatMessage, Conversation, Ndr
from app.safety import Throttle
from app.security import chat_token, read_chat_token
from app.timeline import Entry, read_timeline
from app.tms.client import TmsError
from app.tms.ingest import save_ndrs

router = APIRouter(prefix="/api")
# Anyone may open the demo, and each new chat uses the TMS rate limit.
new_demos = Throttle(limit=6, seconds=60)


class ChatText(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


class DemoRequest(BaseModel):
    reason: Literal[
        "CUSTOMER_NOT_REACHABLE",
        "ADDRESS_ISSUE",
        "FUTURE_DELIVERY_REQUESTED",
        "CUSTOMER_REFUSED",
        "COD_NOT_READY",
    ]
    language: Literal["en", "hi", "ta"] | None = None
    name: str = Field(default="Asha", min_length=1, max_length=40)


async def _conversation(request: Request, token: str) -> Conversation:
    conversation_id = read_chat_token(token)
    if conversation_id is not None:
        async with request.app.state.sessions() as session:
            if chat := await session.get(Conversation, conversation_id):
                return chat
    raise HTTPException(404, "This chat link is not valid")


def _is_demo(chat: Conversation) -> bool:
    return get_settings().demo_enabled and chat.source == "demo"


@router.get("/chat/{token}")
async def read_chat(token: str, request: Request) -> dict:
    chat = await _conversation(request, token)
    async with request.app.state.sessions() as session:
        rows = await session.scalars(
            select(ChatMessage)
            .where(ChatMessage.conversation_id == chat.id)
            .order_by(ChatMessage.id)
        )
        messages = [
            {"id": m.id, "sender": m.sender, "text": m.text, "at": m.created_at} for m in rows
        ]
    return {
        "brand": chat.ndr.brand,
        "item": chat.ndr.items[0]["name"] if chat.ndr.items else "",
        "opted_out": chat.state == "opted_out",
        "with_team": chat.state in WITH_HUMAN,
        "demo": _is_demo(chat),
        "suggestions": suggest(
            chat.state, chat.question, chat.details, chat.language, datetime.now(UTC)
        ),
        "messages": messages,
    }


@router.post("/chat/{token}/messages")
async def send_message(token: str, body: ChatText, request: Request) -> dict:
    chat = await _conversation(request, token)
    await request.app.state.agent.receive(chat.id, body.text)
    return await read_chat(token, request)


@router.get("/demo")
async def demo_available() -> dict[str, bool]:
    return {"enabled": get_settings().demo_enabled}


@router.get("/demo/timeline/{token}")
async def demo_timeline(token: str, request: Request) -> list[Entry]:
    """The internal history. Only for demo chats; real ones belong in the ops console."""
    chat = await _conversation(request, token)
    if not _is_demo(chat):
        raise HTTPException(404)
    async with request.app.state.sessions() as session:
        return await read_timeline(session, chat.ndr.tenant_id, chat.ndr.awb)


@router.post("/demo/conversations")
async def start_demo(body: DemoRequest, request: Request) -> dict[str, str]:
    """Create a fresh failed delivery in the TMS and open its chat."""
    state = request.app.state
    if not get_settings().demo_enabled or state.poll_client is None:
        raise HTTPException(404)
    if not new_demos.allow():
        raise HTTPException(429, "Too many new chats. Please try again in a minute.")
    try:
        event = await state.poll_client.create_test_ndr(body.reason, body.language, body.name)
    except TmsError:
        raise HTTPException(503, "The TMS is not responding. Please try again.") from None
    await save_ndrs(state.sessions, state.poll_tenant_id, [event])
    async with state.sessions() as session:
        ndr = await session.scalar(
            select(Ndr).where(Ndr.tenant_id == state.poll_tenant_id, Ndr.ndr_id == event["ndr_id"])
        )
    chat = await state.agent.start(ndr, "demo")
    return {"token": chat_token(chat.id)}
