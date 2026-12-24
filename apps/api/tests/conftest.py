"""Shared deterministic fixtures for API tests."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client() -> Iterator[TestClient]:
    """Provide an in-process client without requiring a running database."""

    with TestClient(app) as test_client:
        yield test_client
