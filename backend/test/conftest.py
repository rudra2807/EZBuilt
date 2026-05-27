"""
Test configuration and shared fixtures for the test/ directory.

This conftest provides automatic skipping for tests that require external
infrastructure (PostgreSQL test database, AWS/S3) when those resources
are not available.
"""

import asyncio
import pytest


def _check_db_available():
    """Returns True if the test PostgreSQL database is reachable."""
    try:
        import asyncpg

        async def _connect():
            conn = await asyncpg.connect(
                "postgresql://postgres:master@localhost:5432/ezbuilt_test",
                timeout=2
            )
            await conn.close()

        asyncio.get_event_loop().run_until_complete(_connect())
        return True
    except Exception:
        return False


DB_AVAILABLE = _check_db_available()

# Test files that require a live PostgreSQL test database
_DB_TEST_FILES = [
    'test_deployment_api_errors',
    'test_deployment_api_properties',
    'test_deployment_integration',
    'test_deployment_repository_properties',
    'test_firebase_removal_properties',
    'test_history_api_properties',
    'test_history_api_unit',
    # s3_integration has one real-DB integration test at the bottom
    'test_s3_integration_properties',
]


@pytest.fixture(autouse=True)
def skip_if_no_db(request):
    """Skip tests in files that require the test database when it is not available."""
    if not DB_AVAILABLE:
        module_name = request.module.__name__
        if any(f in module_name for f in _DB_TEST_FILES):
            pytest.skip("Test database not available (postgresql://localhost:5432/ezbuilt_test)")
