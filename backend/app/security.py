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
