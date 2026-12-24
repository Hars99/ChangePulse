"""PostgreSQL coverage for operator dashboard reporting data."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import pytest
from alembic.config import Config
from pytest import MonkeyPatch
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from alembic import command
from app.models import Source, SourceVersion
from app.reporting import ReportingService
from packages.evaluation.engine import EvaluationRunner
from packages.rag.core import Evidence, Retriever


class _EmptyRetriever:
    def search(
        self,
        question: str,
        mode: str,
        top_k: int,
        as_of: datetime | None,
        source_scopes: tuple[str, ...] | None = None,
    ) -> list[Evidence]:
        del question, mode, top_k, as_of, source_scopes
        return []


@pytest.mark.integration
def test_reporting_uses_persisted_public_source_and_evaluation_data(
    integration_database_url: str, monkeypatch: MonkeyPatch
) -> None:
    """Counts, runs, and failed cases are derived from PostgreSQL, not dashboard fixtures."""

    monkeypatch.setenv("CHANGE_PULSE_DATABASE_URL", integration_database_url)
    command.upgrade(Config(str(Path(__file__).parents[2] / "alembic.ini")), "head")
    engine = create_engine(integration_database_url)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "TRUNCATE evaluation_case_results, evaluation_runs, chunks, ingestion_jobs, "
                    "sync_cursors, source_versions, sources CASCADE"
                )
            )
        with Session(engine) as session:
            source = Source(
                source_type="github_release",
                owner="fastapi",
                collection="fastapi",
                upstream_id="reporting-fixture",
                canonical_url="https://example.test/release",
                title="Reporting fixture",
                visibility="public",
            )
            session.add(source)
            session.flush()
            session.add(
                SourceVersion(
                    source_id=source.id,
                    upstream_version="fixture",
                    content_hash="f" * 64,
                    body="public reporting fixture",
                    source_updated_at=datetime(2026, 1, 1, tzinfo=UTC),
                    observed_at=datetime(2026, 1, 1, tzinfo=UTC),
                    indexed_at=datetime(2026, 1, 1, tzinfo=UTC),
                    is_current=True,
                    is_deleted=False,
                )
            )
            session.commit()
        report = EvaluationRunner(engine, cast(Retriever, _EmptyRetriever())).run()
        service = ReportingService(engine)

        sources = service.sources()
        runs = service.evaluation_runs()
        detail = service.evaluation_run(report.run_id)

        assert sources["counts"] == {
            "source_count": 1,
            "current_version_count": 1,
            "indexed_version_count": 1,
            "indexed_chunk_count": 0,
        }
        assert runs[0]["id"] == report.run_id
        assert runs[0]["provider_kind"] == "deterministic"
        assert detail is not None
        failures = detail["failures"]
        assert isinstance(failures, list) and failures
        assert failures[0]["question"] is not None
    finally:
        engine.dispose()
