import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Tenant
from app.security import decrypt, encrypt, fingerprint
from app.tms.client import TmsClient
from app.tms.limiter import RateLimiter


class TmsRegistry:
    """Gives each tenant one client, so all its calls share one rate limiter."""

    def __init__(self, http: httpx.AsyncClient) -> None:
        self._http = http
        self._clients: dict[int, TmsClient] = {}

    def client_for(self, tenant: Tenant) -> TmsClient:
        if tenant.id not in self._clients:
            self._clients[tenant.id] = TmsClient(
                self._http, decrypt(tenant.api_key_encrypted), RateLimiter()
            )
        return self._clients[tenant.id]


async def get_or_create_tenant(session: AsyncSession, api_key: str) -> Tenant:
    mark = fingerprint(api_key)
    await session.execute(
        insert(Tenant)
        .values(key_fingerprint=mark, api_key_encrypted=encrypt(api_key))
        .on_conflict_do_nothing(index_elements=["key_fingerprint"])
    )
    return (await session.scalars(select(Tenant).where(Tenant.key_fingerprint == mark))).one()
