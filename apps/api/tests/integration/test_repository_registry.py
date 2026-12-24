"""Repository registry uniqueness, authorization scope and disable checks."""

from pathlib import Path

import pytest
from alembic.config import Config
from pytest import MonkeyPatch
from sqlalchemy import create_engine, text

from alembic import command
from app.repository_registry import RepositoryRegistry


@pytest.mark.integration
def test_repository_channel_uniqueness_and_disable(
    integration_database_url: str, monkeypatch: MonkeyPatch
) -> None:
    monkeypatch.setenv("CHANGE_PULSE_DATABASE_URL", integration_database_url)
    command.upgrade(Config(str(Path(__file__).parents[2] / "alembic.ini")), "head")
    engine = create_engine(integration_database_url)
    try:
        with engine.begin() as connection:
            connection.execute(text("TRUNCATE public_repositories"))
        registry = RepositoryRegistry(engine)
        assert registry.register("fastapi/fastapi", "CFASTAPI1")["active"] is True
        assert registry.register("php/php-src", "CPHPSRC1")["active"] is True
        assert registry.resolve_channel("CFASTAPI1") == "fastapi/fastapi"
        assert registry.resolve_channel("CPHPSRC1") == "php/php-src"
        assert registry.is_active("fastapi/fastapi")
        assert registry.is_active("php/php-src")
        assert not registry.is_active("other/repo")
        with pytest.raises(ValueError, match="already_registered"):
            registry.register("php/php-src", "CFASTAPI1")
        with pytest.raises(ValueError, match="repository_not_approved"):
            registry.register("other/repo", "COTHER1")
        assert registry.disable("fastapi/fastapi") is True
        assert registry.resolve_channel("CFASTAPI1") is None
        assert not registry.is_active("fastapi/fastapi")
        assert registry.is_active("php/php-src")
        assert registry.resolve_channel("CPHPSRC1") == "php/php-src"
    finally:
        engine.dispose()
