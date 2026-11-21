"""Requires an existing shadow PostgreSQL; does not seed or mutate fixture data."""
import pytest

from adaptivedb.config import get_settings
from adaptivedb.validator.shadow_executor import ShadowExecutor

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


async def test_shadow_rejects_writes():
    executor = ShadowExecutor(get_settings())
    with pytest.raises(Exception, match="read-only"):
        await executor._run_query("DELETE FROM pg_catalog.pg_class WHERE false", [])


async def test_local_settings_do_not_leak_to_next_execution():
    executor = ShadowExecutor(get_settings())
    query = "SELECT current_setting('enable_hashjoin')"
    native = await executor._run_query(query, [])
    value = "off" if native[2] == (await executor._run_query(query, ["SET LOCAL enable_hashjoin = on"]))[2] else "on"
    await executor._run_query(query, [f"SET LOCAL enable_hashjoin = {value}"])
    after = await executor._run_query(query, [])
    assert native[2] == after[2]
