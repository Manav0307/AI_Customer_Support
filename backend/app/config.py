from functools import lru_cache

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LOCAL_SECRET = "local-development-only"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    environment: str = "local"
    database_url: str = "postgresql+asyncpg://ndr:ndr@127.0.0.1:5440/ndr"
    # Encrypts stored TMS keys and protects the webhook URL.
    app_secret: SecretStr = SecretStr(LOCAL_SECRET)

    tms_base_url: str = "http://127.0.0.1:9010"
    tms_api_key: SecretStr = SecretStr("")

    worker_enabled: bool = True
    eval_hooks_enabled: bool = False

    @field_validator("database_url")
    @classmethod
    def use_async_driver(cls, value: str) -> str:
        """Render gives postgres:// URLs, but SQLAlchemy needs the driver named."""
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                return "postgresql+asyncpg://" + value.removeprefix(prefix)
        return value

    @model_validator(mode="after")
    def require_a_real_secret(self) -> "Settings":
        if self.environment != "local" and len(self.app_secret.get_secret_value()) < 32:
            raise ValueError("APP_SECRET must have at least 32 characters outside local use")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
