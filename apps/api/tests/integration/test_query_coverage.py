"""Coverage wording is derived from sync metadata, never a claim of completeness."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic.config import Config
from pytest import MonkeyPatch
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from alembic import command
from app.query_service import get_coverage_note


@pytest.mark.integration
def test_coverage_note_reports_oldest_sync_and_incomplete_stream(
    integration_database_url: str, monkeypatch: MonkeyPatch
) -> None:
    command.upgrade(Config(str(Path(__file__).parents[2] / "alembic.ini")), "head")
    engine = create_engine(integration_database_url)
    monkeypatch.setattr("app.query_service.get_engine", lambda: engine)
    try:
        with engine.begin() as connection:
            connection.execute(text("TRUNCATE sync_cursors"))
            connection.execute(
                text(
                    "INSERT INTO sync_cursors (id, source_group, status, last_success_at) "
                    "VALUES (gen_random_uuid(), 'github:php/php-src:code', 'synced', :at), "
                    "(gen_random_uuid(), 'github:php/php-src:issues', 'failed', NULL)"
                ),
                {"at": datetime(2026, 1, 1, tzinfo=UTC)},
            )
        note = get_coverage_note(("php/php-src",))
        assert "selected public code files" in note
        assert "2026-01-01 00:00 UTC" in note
        assert "incomplete" in note
        assert "does not prove complete" in note
    finally:
        engine.dispose()


def test_documentation_only_coverage_note_does_not_claim_freshness() -> None:
    note = get_coverage_note(("pydantic/official-docs",))
    assert "not guaranteed" in note


def test_coverage_metadata_failure_does_not_break_answer(monkeypatch: MonkeyPatch) -> None:
    def unavailable() -> None:
        raise SQLAlchemyError("simulated")

    monkeypatch.setattr("app.query_service.get_engine", unavailable)
    note = get_coverage_note(("php/php-src",))
    assert "Sync status is unavailable" in note
