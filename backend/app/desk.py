"""Login for the operations console."""

import hmac
import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, SecretStr

from app.config import get_settings
from app.safety import Throttle
from app.security import SESSION_HOURS, read_session, session_token

COOKIE = "desk"
router = APIRouter(prefix="/api")
attempts = Throttle(limit=10, seconds=60)
new_guests = Throttle(limit=60, seconds=60)
GUEST = "Guest "


class Login(BaseModel):
    # The timeline names the person behind each manual change.
    name: str = Field(min_length=2, max_length=40, pattern=r"^[^\x00-\x1f|]+$")
    password: SecretStr


def desk_user(request: Request) -> str:
    """The name of the person logged in.

    Guests may read, with private details removed, and act in demo chats. Everything else
    is refused here, so a new endpoint is closed to them unless we open it.
    """
    settings = get_settings()
    name, guest = read_session(request.cookies.get(COOKIE, "")) or ("", False)
    allowed = settings.demo_enabled if guest else settings.console_password.get_secret_value()
    if not name or not allowed:
        raise HTTPException(401, "Please log in")
    in_chat = request.url.path.startswith("/api/conversations/")  # checks the chat itself
    if guest and request.method != "GET" and not in_chat:
        raise HTTPException(403, "Guests can only do this in demo chats.")
    request.state.guest = guest
    return name


DeskUser = Annotated[str, Depends(desk_user)]


@router.post("/login")
async def login(body: Login, response: Response) -> dict[str, str | bool]:
    settings = get_settings()
    password = settings.console_password.get_secret_value()
    if not password:
        raise HTTPException(503, "The console has no password yet. Set CONSOLE_PASSWORD.")
    if not attempts.allow():
        raise HTTPException(429, "Too many attempts. Please wait a minute.")
    if not hmac.compare_digest(body.password.get_secret_value().encode(), password.encode()):
        raise HTTPException(401, "Wrong password")
    name = body.name.strip()
    if name.lower().startswith(GUEST.strip().lower()):
        raise HTTPException(422, "Please use your own name")
    _remember(response, session_token(name))
    return {"name": name, "guest": False}


@router.post("/guest")
async def enter_as_guest(response: Response) -> dict[str, str | bool]:
    """Lets visitors try the console without a password. Only on a demo server."""
    if not get_settings().demo_enabled:
        raise HTTPException(404)
    if not new_guests.allow():
        raise HTTPException(429, "Too many visitors at once. Please wait a minute.")
    name = f"{GUEST}{secrets.randbelow(9000) + 1000}"
    _remember(response, session_token(name, guest=True))
    return {"name": name, "guest": True}


def _remember(response: Response, token: str) -> None:
    response.set_cookie(
        COOKIE,
        token,
        max_age=SESSION_HOURS * 3600,
        httponly=True,
        samesite="strict",  # other websites cannot act as the logged-in person
        secure=get_settings().environment != "local",
    )


@router.post("/logout")
async def logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(COOKIE)
    return {"ok": True}


@router.get("/me")
async def me(user: DeskUser, request: Request) -> dict[str, str | bool]:
    return {"name": user, "guest": request.state.guest}
