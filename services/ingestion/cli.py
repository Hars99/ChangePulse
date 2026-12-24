"""Command-line entry point for one bounded public-source synchronization pass."""

from __future__ import annotations

import argparse
import json
import threading

from app.config import Settings
from app.db import get_engine
from app.repository_registry import APPROVED_PUBLIC_REPOSITORIES
from packages.rag.core import Indexer, trained_embedder
from services.ingestion.adapters import GitHubAndDocumentationAdapter
from services.ingestion.domain import IngestionError
from services.ingestion.service import IngestionService
from services.ingestion.worker import ContinuousIngestionWorker


def main() -> int:
    """Run the configured allowlisted sync and print metadata-only result JSON."""

    parser = argparse.ArgumentParser(description="Sync ChangePulse allowlisted public sources")
    parser.add_argument("--run-id", help="stable ID for a safe retry of an interrupted run")
    parser.add_argument(
        "--repository",
        choices=sorted(APPROVED_PUBLIC_REPOSITORIES),
        help="sync one approved public repository (no Slack channel required)",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="run one sync-to-index pass (default)")
    mode.add_argument("--watch", action="store_true", help="poll until interrupted")
    arguments = parser.parse_args()
    settings = Settings()
    engine = get_engine()
    repository = arguments.repository or settings.github_repository
    worker = ContinuousIngestionWorker(
        engine,
        IngestionService(engine, GitHubAndDocumentationAdapter(settings, repository=repository)),
        Indexer(
            engine,
            trained_embedder().embed,
            settings.chunk_size_words,
            settings.chunk_overlap_words,
        ),
        settings.ingestion_max_attempts,
    )
    if arguments.watch:
        try:
            worker.watch(settings.ingestion_poll_interval_seconds, threading.Event())
        except KeyboardInterrupt:
            return 0
        return 0
    try:
        outcome = worker.once(arguments.run_id)
    except IngestionError as error:
        print(json.dumps({"status": "failed", "error_code": error.error_code}))
        return 2
    result = outcome.sync_result
    print(
        json.dumps(
            {
                "status": "succeeded",
                "run_id": result.run_id if result else None,
                "streams_completed": result.streams_completed if result else 0,
                "versions_created": result.versions_created if result else 0,
                "unchanged_records": result.unchanged_records if result else 0,
                "stale_records": result.stale_records if result else 0,
                "tombstones_created": result.tombstones_created if result else 0,
                "indexed_versions": outcome.indexed_versions,
                "overlap_skipped": outcome.overlap_skipped,
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
