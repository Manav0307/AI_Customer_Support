import base64
import hashlib
import hmac

from cryptography.fernet import Fernet

from app.config import get_settings


def _derive(purpose: str) -> bytes:
    """One separate key per purpose, all from APP_SECRET."""
    secret = get_settings().app_secret.get_secret_value().encode()
    return hmac.new(secret, purpose.encode(), hashlib.sha256).digest()


def _cipher() -> Fernet:
    return Fernet(base64.urlsafe_b64encode(_derive("encrypt")))


def encrypt(value: str) -> str:
    return _cipher().encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    return _cipher().decrypt(value.encode()).decode()


def fingerprint(value: str) -> str:
    """Stable, irreversible id for a secret, so we can look it up without storing it."""
    return hmac.new(_derive("fingerprint"), value.encode(), hashlib.sha256).hexdigest()


def webhook_token() -> str:
    return _derive("webhook").hex()


def is_webhook_token(value: str) -> bool:
    return hmac.compare_digest(value.encode(), webhook_token().encode())


def chat_token(conversation_id: str) -> str:
    """An unguessable link for one customer's chat."""
    signature = hmac.new(_derive("chat"), conversation_id.encode(), hashlib.sha256).hexdigest()
    return f"{conversation_id}.{signature[:32]}"


def read_chat_token(token: str) -> str | None:
    conversation_id = token.split(".")[0]
    valid = hmac.compare_digest(token.encode(), chat_token(conversation_id).encode())
    return conversation_id if valid else None
