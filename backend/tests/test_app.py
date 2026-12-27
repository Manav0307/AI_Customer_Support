import httpx
import pytest

from app import main
from app.config import Settings


@pytest.mark.parametrize("prefix", ["postgres://", "postgresql://", "postgresql+asyncpg://"])
def test_database_url_always_uses_the_async_driver(prefix):
    settings = Settings(_env_file=None, database_url=f"{prefix}u:p@host/db")
    assert settings.database_url == "postgresql+asyncpg://u:p@host/db"


def test_supabase_connections_are_encrypted():
    url = "postgresql://u:p@x.pooler.supabase.com:5432/postgres"
    assert Settings(_env_file=None, database_url=url).database_url.endswith("?ssl=require")


async def test_health_reports_an_unreachable_database(monkeypatch):
    class BrokenEngine:
        def connect(self):
            raise OSError("no database")

    monkeypatch.setattr(main, "engine", BrokenEngine())
    transport = httpx.ASGITransport(main.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://app") as client:
        response = await client.get("/health")
        assert (await client.head("/health")).status_code == 503
    assert response.status_code == 503
    assert response.json()["database"] == "unavailable"


def test_a_deployment_needs_its_own_secret():
    with pytest.raises(ValueError, match="APP_SECRET"):
        Settings(_env_file=None, environment="production")
