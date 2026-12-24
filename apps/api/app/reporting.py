"""Read-only operator reporting over persisted public-source metadata."""

from __future__ import annotations

import secrets
from collections.abc import Mapping
from typing import Any

from fastapi import HTTPException, Request, status
from sqlalchemy import Engine, text

from app.config import Settings
from packages.evaluation.engine import load_dataset

OPERATOR_TOKEN_HEADER = "X-ChangePulse-Operator-Token"


def require_operator(request: Request) -> None:
    """Require the configured local operator token without reflecting it in errors."""

    expected = Settings().operator_token
    supplied = request.headers.get(OPERATOR_TOKEN_HEADER)
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="operator reporting is not configured",
        )
    if not supplied or not secrets.compare_digest(supplied, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="operator access required",
        )


class ReportingService:
    """Expose only dashboard-safe metadata; never source bodies, answers, or secrets."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def sources(self) -> dict[str, object]:
        """Return public-source inventory, indexing counts, and cursor health."""

        with self._engine.connect() as connection:
            counts = connection.execute(
                text(
                    "SELECT "
                    "count(DISTINCT sources.id) AS source_count, "
                    "count(DISTINCT source_versions.id) FILTER (WHERE source_versions.is_current "
                    "AND NOT source_versions.is_deleted) AS current_version_count, "
                    "count(DISTINCT source_versions.id) FILTER (WHERE source_versions.is_current "
                    "AND NOT source_versions.is_deleted "
                    "AND source_versions.indexed_at IS NOT NULL) "
                    "AS indexed_version_count, "
                    "count(DISTINCT chunks.id) FILTER (WHERE source_versions.is_current "
                    "AND NOT source_versions.is_deleted "
                    "AND source_versions.indexed_at IS NOT NULL) "
                    "AS indexed_chunk_count "
                    "FROM sources LEFT JOIN source_versions "
                    "ON source_versions.source_id = sources.id "
                    "LEFT JOIN chunks ON chunks.source_version_id = source_versions.id "
                    "WHERE sources.visibility = 'public'"
                )
            ).mappings().one()
            groups = connection.execute(
                text(
                    "SELECT sources.owner, sources.collection, sources.source_type, "
                    "count(DISTINCT sources.id) AS source_count, "
                    "count(DISTINCT source_versions.id) FILTER (WHERE source_versions.is_current "
                    "AND NOT source_versions.is_deleted "
                    "AND source_versions.indexed_at IS NOT NULL) AS indexed_version_count, "
                    "max(source_versions.observed_at) AS last_observed_at, "
                    "max(source_versions.indexed_at) AS last_indexed_at "
                    "FROM sources LEFT JOIN source_versions "
                    "ON source_versions.source_id = sources.id "
                    "WHERE sources.visibility = 'public' "
                    "GROUP BY sources.owner, sources.collection, sources.source_type "
                    "ORDER BY sources.owner, sources.collection, sources.source_type"
                )
            ).mappings().all()
            cursors = connection.execute(
                text(
                    "SELECT source_group, status, last_attempt_at, last_success_at, "
                    "last_error IS NOT NULL AS has_error FROM sync_cursors ORDER BY source_group"
                )
            ).mappings().all()
        return {
            "counts": dict(counts),
            "source_groups": [dict(row) for row in groups],
            "sync_cursors": [dict(row) for row in cursors],
        }

    def evaluation_runs(self) -> list[dict[str, object]]:
        """List persisted evaluation runs with only safe configuration and aggregates."""

        with self._engine.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT id::text AS id, dataset_version, dataset_hash, corpus_snapshot_hash, "
                    "status, "
                    "configuration_json, aggregate_json, started_at, completed_at "
                    "FROM evaluation_runs ORDER BY completed_at DESC NULLS LAST, started_at DESC"
                )
            ).mappings().all()
        return [self._run_summary(dict(row)) for row in rows]

    def evaluation_run(self, run_id: str) -> dict[str, object] | None:
        """Return one persisted run and its redacted failed-case details."""

        with self._engine.connect() as connection:
            run = connection.execute(
                text(
                    "SELECT id::text AS id, dataset_version, dataset_hash, corpus_snapshot_hash, "
                    "status, "
                    "configuration_json, aggregate_json, started_at, completed_at "
                    "FROM evaluation_runs WHERE id::text = :run_id"
                ),
                {"run_id": run_id},
            ).mappings().one_or_none()
            if run is None:
                return None
            results = connection.execute(
                text(
                    "SELECT case_id, mode, answerable, recall_at_5, reciprocal_rank, "
                    "citation_valid, citation_support, abstained, failure_code, latency_ms, "
                    "retrieved_source_version_ids "
                    "FROM evaluation_case_results WHERE run_id::text = :run_id "
                    "ORDER BY mode, case_id"
                ),
                {"run_id": run_id},
            ).mappings().all()
        details = self._run_summary(dict(run))
        details["failures"] = self._failures([dict(row) for row in results])
        return details

    @staticmethod
    def _run_summary(row: Mapping[str, Any]) -> dict[str, object]:
        configuration = (
            row["configuration_json"] if isinstance(row["configuration_json"], dict) else {}
        )
        aggregate = row["aggregate_json"] if isinstance(row["aggregate_json"], dict) else {}
        provider = configuration.get("generation_provider", "none")
        return {
            "id": row["id"],
            "dataset_version": row["dataset_version"],
            "dataset_hash": row["dataset_hash"],
            "corpus_snapshot_hash": row["corpus_snapshot_hash"],
            "status": row["status"],
            "configuration": {
                key: configuration[key]
                for key in (
                    "top_k",
                    "modes",
                    "embedding_model",
                    "generation_provider",
                    "generation_concurrency",
                    "generation_usage",
                )
                if key in configuration
            },
            "provider_kind": "hosted" if provider in {"groq", "gemini"} else "deterministic",
            "aggregate": aggregate,
            "started_at": row["started_at"],
            "completed_at": row["completed_at"],
        }

    @staticmethod
    def _failures(rows: list[Mapping[str, Any]]) -> list[dict[str, object]]:
        _, cases, _ = load_dataset()
        labels = {case.case_id: case for case in cases}
        failures: list[dict[str, object]] = []
        for row in rows:
            is_retrieval_failure = (
                row["mode"] in {"lexical", "dense", "hybrid"}
                and row["answerable"]
                and (row["recall_at_5"] is None or float(row["recall_at_5"]) < 1)
            )
            is_generation_failure = (
                row["failure_code"] is not None or row["citation_valid"] is False
            )
            if not is_retrieval_failure and not is_generation_failure:
                continue
            label = labels.get(row["case_id"])
            failures.append(
                {
                    "case_id": row["case_id"],
                    "question": label.question if label else None,
                    "category": label.category if label else None,
                    "mode": row["mode"],
                    "recall_at_5": row["recall_at_5"],
                    "reciprocal_rank": row["reciprocal_rank"],
                    "citation_valid": row["citation_valid"],
                    "citation_support": row["citation_support"],
                    "abstained": row["abstained"],
                    "failure_code": row["failure_code"],
                    "latency_ms": row["latency_ms"],
                    "retrieved_source_version_ids": row["retrieved_source_version_ids"],
                }
            )
        return failures
