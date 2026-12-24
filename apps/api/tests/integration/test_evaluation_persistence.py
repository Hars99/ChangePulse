"""PostgreSQL persistence coverage for reproducible evaluation runs."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import cast

import pytest
from alembic.config import Config
from pytest import MonkeyPatch
from sqlalchemy import create_engine, text

from alembic import command
from packages.evaluation.engine import EvaluationRunner
from packages.rag.core import Evidence, Retriever


class _DeterministicRetriever:
    """Avoid model and corpus variability while exercising PostgreSQL run persistence."""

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
def test_evaluation_run_and_per_case_results_are_persisted(
    integration_database_url: str, monkeypatch: MonkeyPatch
) -> None:
    """A retrieval-only run persists a reproducible parent and all 120 mode outcomes."""

    monkeypatch.setenv("CHANGE_PULSE_DATABASE_URL", integration_database_url)
    config = Config(str(Path(__file__).parents[2] / "alembic.ini"))
    command.upgrade(config, "head")
    engine = create_engine(integration_database_url)
    try:
        report = EvaluationRunner(
            engine, cast(Retriever, _DeterministicRetriever()), sleeper=lambda _: None
        ).run()
        with engine.connect() as connection:
            stored = connection.execute(
                text(
                    "SELECT dataset_version, status, "
                    "(SELECT count(*) FROM evaluation_case_results "
                    " WHERE run_id = evaluation_runs.id) AS result_count "
                    "FROM evaluation_runs WHERE id = :run_id"
                ),
                {"run_id": report.run_id},
            ).one()
        assert stored == ("fastapi_public_v1", "completed", 120)
    finally:
        engine.dispose()
