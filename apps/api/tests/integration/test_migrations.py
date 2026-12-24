"""PostgreSQL migration checks, enabled only against an explicit test database."""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic.config import Config
from pytest import MonkeyPatch
from sqlalchemy import create_engine, inspect

from alembic import command


@pytest.mark.integration
def test_core_tables_are_created(integration_database_url: str, monkeypatch: MonkeyPatch) -> None:
    """The initial revision creates the source and job metadata tables."""

    monkeypatch.setenv("CHANGE_PULSE_DATABASE_URL", integration_database_url)
    project_root = Path(__file__).parents[2]
    config = Config(str(project_root / "alembic.ini"))
    command.upgrade(config, "head")

    engine = create_engine(integration_database_url)
    assert {"sources", "source_versions", "ingestion_jobs", "sync_cursors"} <= set(
        inspect(engine).get_table_names()
    )
