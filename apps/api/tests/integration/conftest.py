"""Opt-in PostgreSQL integration fixtures for local Compose testing."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from sqlalchemy.engine import make_url

from app.config import Settings


@pytest.fixture(scope="session")
def integration_database_url() -> Iterator[str]:
    """Yield an explicitly configured disposable test database URL only."""

    database_url = Settings().test_database_url
    if not database_url:
        pytest.skip("set CHANGE_PULSE_TEST_DATABASE_URL to run database integration tests")
    if make_url(database_url).database != "changepulse_test":
        pytest.fail("CHANGE_PULSE_TEST_DATABASE_URL must target the changepulse_test database")
    yield database_url
