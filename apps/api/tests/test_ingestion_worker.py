"""Deterministic orchestration tests without a database or live public sources."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import cast

from sqlalchemy import Engine

from packages.rag.core import Indexer
from services.ingestion.domain import IngestionError
from services.ingestion.service import IngestionService, SyncResult
from services.ingestion.worker import ContinuousIngestionWorker


class _ScalarResult:
    def scalar_one(self) -> bool:
        return True


class _Connection:
    def __enter__(self) -> _Connection:
        return self

    def __exit__(self, exception_type: object, exception: object, traceback: object) -> None:
        del exception_type, exception, traceback

    def execute(self, statement: object, parameters: object) -> _ScalarResult:
        del statement, parameters
        return _ScalarResult()


class _Engine:
    def connect(self) -> _Connection:
        return _Connection()


@dataclass
class _Indexer:
    calls: int = 0

    def index_pending(self) -> int:
        self.calls += 1
        return 2


class _RetryingIngestion:
    def __init__(self) -> None:
        self.run_ids: list[str] = []

    def sync(self, run_id: str) -> SyncResult:
        self.run_ids.append(run_id)
        if len(self.run_ids) == 1:
            raise IngestionError("temporary")
        return SyncResult(run_id, 1, 1, 0, 0, 0)


class _BlockingIngestion:
    def __init__(self) -> None:
        self.started = threading.Event()
        self.release = threading.Event()

    def sync(self, run_id: str) -> SyncResult:
        self.started.set()
        assert self.release.wait(timeout=2)
        return SyncResult(run_id, 1, 0, 1, 0, 0)


def _no_sleep(_: float) -> None:
    """Avoid real waits in deterministic polling tests."""


def _worker(
    ingestion: object,
    indexer: object,
    sleeper: Callable[[float], None] = _no_sleep,
) -> ContinuousIngestionWorker:
    return ContinuousIngestionWorker(
        cast(Engine, _Engine()),
        cast(IngestionService, ingestion),
        cast(Indexer, indexer),
        max_attempts=2,
        sleeper=sleeper,
    )


def test_worker_retries_with_stable_run_id_then_indexes() -> None:
    """Transient source failure backs off, reuses its event key, and indexes only after success."""

    delays: list[float] = []
    ingestion = _RetryingIngestion()
    indexer = _Indexer()
    worker = _worker(ingestion, indexer, delays.append)

    result = worker.once("stable-retry")

    assert result.attempts == 2
    assert result.indexed_versions == 2
    assert ingestion.run_ids == ["stable-retry", "stable-retry"]
    assert delays == [1.0]
    assert indexer.calls == 1


def test_worker_skips_a_local_overlapping_run() -> None:
    """A slow active pass prevents a second worker call from entering sync or indexing."""

    ingestion = _BlockingIngestion()
    indexer = _Indexer()
    worker = _worker(ingestion, indexer)
    results: list[object] = []
    thread = threading.Thread(target=lambda: results.append(worker.once("first")))
    thread.start()
    assert ingestion.started.wait(timeout=1)

    skipped = worker.once("second")
    ingestion.release.set()
    thread.join(timeout=2)

    assert skipped.overlap_skipped is True
    assert len(results) == 1
    assert indexer.calls == 1
