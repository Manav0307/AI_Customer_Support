"""The operations desk's private API. Everything here except the login needs a login."""

import hmac
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, SecretStr

from app.config import get_settings
from app.safety import Throttle
from app.security import SESSION_HOURS, read_session, session_token
from app.timeline import Entry, read_timeline

COOKIE = "desk"
router = APIRouter(prefix="/api")
attempts = Throttle(limit=10, seconds=60)


class Login(BaseModel):
    # The timeline names the person behind each manual change.
    name: str = Field(min_length=2, max_length=40, pattern=r"^[^\x00-\x1f|]+$")
    password: SecretStr


def desk_user(request: Request) -> str:
    """The name of the person logged in. Refuses everyone if no password is set."""
    if get_settings().console_password.get_secret_value():
        if name := read_session(request.cookies.get(COOKIE, "")):
            return name
    raise HTTPException(401, "Please log in")


DeskUser = Annotated[str, Depends(desk_user)]


@router.post("/login")
async def login(body: Login, response: Response) -> dict[str, str]:
    settings = get_settings()
    password = settings.console_password.get_secret_value()
    if not password:
        raise HTTPException(503, "The console has no password yet. Set CONSOLE_PASSWORD.")
    if not attempts.allow():
        raise HTTPException(429, "Too many attempts. Please wait a minute.")
    if not hmac.compare_digest(body.password.get_secret_value().encode(), password.encode()):
        raise HTTPException(401, "Wrong password")
    name = body.name.strip()
    response.set_cookie(
        COOKIE,
        session_token(name),
        max_age=SESSION_HOURS * 3600,
        httponly=True,
        samesite="strict",  # other websites cannot act as the logged-in person
        secure=settings.environment != "local",
    )
    return {"name": name}


@router.post("/logout")
async def logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(COOKIE)
    return {"ok": True}


@router.get("/me")
async def me(user: DeskUser) -> dict[str, str]:
    return {"name": user}


@router.get("/shipments/{awb}/timeline")
async def timeline(awb: str, request: Request, _: DeskUser) -> list[Entry]:
    async with request.app.state.sessions() as session:
        entries = await read_timeline(session, request.app.state.poll_tenant_id, awb)
    if not entries:
        raise HTTPException(404, "No such shipment")
    return entries
