"""AdaptiveShop DB layer — pooled async connections to primary Postgres.

The pool lives on ``app.state`` (opened/closed by the app lifespan) so each
TestClient/app instance gets a pool bound to its own event loop. A
process-global singleton binds to the first loop and hangs later loops.
"""
from __future__ import annotations

from collections.abc import AsyncGenerator

from fastapi import Request
from psycopg_pool import AsyncConnectionPool

from adaptivedb.config import PostgresSettings


async def open_pool(app) -> None:
    pool = AsyncConnectionPool(PostgresSettings().dsn, open=False)
    await pool.open()
    app.state.pool = pool


async def close_pool(app) -> None:
    pool = getattr(app.state, "pool", None)
    if pool is not None:
        await pool.close()


async def get_conn(request: Request) -> AsyncGenerator:
    pool: AsyncConnectionPool | None = getattr(request.app.state, "pool", None)
    if pool is None:
        pool = AsyncConnectionPool(PostgresSettings().dsn, open=False)
        await pool.open()
        request.app.state.pool = pool
    async with pool.connection() as conn:
        yield conn
