from functools import lru_cache

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LOCAL_SECRET = "local-development-only"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    environment: str = "local"
    database_url: str = "postgresql+asyncpg://ndr:ndr@127.0.0.1:5440/ndr"
    database_connections: int = 10  # Supabase allows 15 on its free plan
    # Encrypts stored TMS keys and protects the webhook URL.
    app_secret: SecretStr = SecretStr(LOCAL_SECRET)

    tms_base_url: str = "http://127.0.0.1:9010"
    tms_api_key: SecretStr = SecretStr("")

    # Where the TMS can reach us. Render sets it. Empty means polling only.
    public_url: str = Field(
        default="", validation_alias=AliasChoices("PUBLIC_URL", "RENDER_EXTERNAL_URL")
    )

    # AI is used only for messages our own rules cannot understand.
    groq_api_key: SecretStr = SecretStr("")
    gemini_api_key: SecretStr = SecretStr("")

    # Start conversations for deliveries that fail after we connected, if at most this old.
    outreach_enabled: bool = False
    outreach_max_age_hours: int = 24
    reminder_after_minutes: int = 60
    handoff_after_minutes: int = 60

    # Opens the operations console. Empty means nobody can log in.
    console_password: SecretStr = SecretStr("")

    worker_enabled: bool = True
    demo_enabled: bool = False
    eval_hooks_enabled: bool = False

    @field_validator("database_url")
    @classmethod
    def use_async_driver(cls, value: str) -> str:
        """Hosts give postgres:// URLs, but SQLAlchemy needs the driver named."""
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                value = "postgresql+asyncpg://" + value.removeprefix(prefix)
        # Supabase is reached over the internet, so always encrypt.
        if ".supabase.co" in value and "ssl=" not in value:
            value += ("&" if "?" in value else "?") + "ssl=require"
        return value

    @model_validator(mode="after")
    def require_a_real_secret(self) -> "Settings":
        if self.environment != "local" and len(self.app_secret.get_secret_value()) < 32:
            raise ValueError("APP_SECRET must have at least 32 characters outside local use")
        password = self.console_password.get_secret_value()
        if self.environment != "local" and 0 < len(password) < 12:
            raise ValueError("CONSOLE_PASSWORD must have at least 12 characters")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
