from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from opspilot.config import Settings


def create_engine(settings: Settings) -> AsyncEngine:
    # pool_pre_ping replaces connections the database closed while they sat idle
    return create_async_engine(
        settings.database_url,
        # Each request holds one connection while it runs: fewer than the concurrent
        # requests, and the rest queue for a connection (seen as p95 under load)
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_pre_ping=True,
    )


def create_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    # expire_on_commit=False keeps loaded objects usable after commit, which async code needs
    return async_sessionmaker(engine, expire_on_commit=False)
