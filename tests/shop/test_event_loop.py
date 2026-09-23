import asyncio
import sys

import shop.app  # noqa: F401 -- import applies event-loop policy side effect


def test_selector_policy_on_windows():
    if sys.platform != "win32":
        import pytest

        pytest.skip("Windows-only")
    assert isinstance(asyncio.get_event_loop_policy(), asyncio.WindowsSelectorEventLoopPolicy)
