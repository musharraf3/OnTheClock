import os

import pytest
import pytest_asyncio


@pytest_asyncio.fixture
async def env():
    """Temporal's time-skipping test server, or a skip if it can't start here.

    The server binary downloads on first use. CI sets
    ONTHECLOCK_REQUIRE_TEMPORAL=1 so a download problem fails the build
    instead of quietly skipping the workflow tests.
    """
    from temporalio.testing import WorkflowEnvironment

    try:
        e = await WorkflowEnvironment.start_time_skipping()
    except RuntimeError as exc:
        if os.environ.get("ONTHECLOCK_REQUIRE_TEMPORAL") == "1":
            raise
        pytest.skip(f"Temporal test server unavailable: {exc}")
    try:
        yield e
    finally:
        await e.shutdown()
