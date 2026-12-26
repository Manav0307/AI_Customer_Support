from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import get_settings


class Base(DeclarativeBase):
    pass


engine: AsyncEngine = create_async_engine(
    get_settings().database_url,
    pool_pre_ping=True,
    pool_size=get_settings().database_connections,
    max_overflow=0,
    hide_parameters=True,  # error messages would otherwise contain names and addresses
)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
