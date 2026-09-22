"""AdaptiveShop DB layer — pooled async connections to primary Postgres."""
from __future__ import annotations

from collections.abc import AsyncGenerator

from psycopg_pool import AsyncConnectionPool

from adaptivedb.config import PostgresSettings

_pool: AsyncConnectionPool | None = None


def get_pool(dsn: str | None = None) -> AsyncConnectionPool:
    global _pool
    if _pool is None:
        _pool = AsyncConnectionPool(dsn or PostgresSettings().dsn, open=False)
    return _pool


async def get_conn() -> AsyncGenerator:
    pool = get_pool()
    if not pool._opened:
        await pool.open()
    async with pool.connection() as conn:
        yield conn
