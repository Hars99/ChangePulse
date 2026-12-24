"""One bounded polling orchestrator for public ingestion followed by local indexing."""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import Engine, text

from packages.rag.core import Indexer
from services.ingestion.domain import IngestionError
from services.ingestion.service import IngestionService, SyncResult

_LOCK_KEY = 4_157_048_005


@dataclass(frozen=True)
class WorkerResult:
    """Metadata-only outcome of one sync-to-searchable orchestration pass."""

    sync_result: SyncResult | None
    indexed_versions: int
    attempts: int
    overlap_skipped: bool = False


class ContinuousIngestionWorker:
    """Serialize public sync runs and index committed changes without another broker."""

    def __init__(
        self,
        engine: Engine,
        ingestion: IngestionService,
        indexer: Indexer,
        max_attempts: int,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self._engine = engine
        self._ingestion = ingestion
        self._indexer = indexer
        self._max_attempts = max_attempts
        self._sleeper = sleeper
        self._local_lock = threading.Lock()

    def once(self, run_id: str | None = None) -> WorkerResult:
        """Run one public sync then index only committed eligible source versions."""

        if not self._local_lock.acquire(blocking=False):
            return WorkerResult(None, 0, 0, overlap_skipped=True)
        try:
            with self._engine.connect() as connection:
                acquired = bool(
                    connection.execute(
                        text("SELECT pg_try_advisory_lock(:lock_key)"), {"lock_key": _LOCK_KEY}
                    ).scalar_one()
                )
                if not acquired:
                    return WorkerResult(None, 0, 0, overlap_skipped=True)
                try:
                    return self._sync_and_index(run_id or str(uuid.uuid4()))
                finally:
                    connection.execute(
                        text("SELECT pg_advisory_unlock(:lock_key)"), {"lock_key": _LOCK_KEY}
                    )
        finally:
            self._local_lock.release()

    def watch(self, poll_interval_seconds: float, stop_event: threading.Event) -> None:
        """Poll safely until requested to stop; an already-running process is skipped."""

        while not stop_event.is_set():
            self.once()
            stop_event.wait(poll_interval_seconds)

    def _sync_and_index(self, run_id: str) -> WorkerResult:
        for attempt in range(1, self._max_attempts + 1):
            try:
                result = self._ingestion.sync(run_id)
                return WorkerResult(result, self._indexer.index_pending(), attempt)
            except IngestionError:
                if attempt == self._max_attempts:
                    raise
                self._sleeper(float(2 ** (attempt - 1)))
        raise AssertionError("bounded ingestion retry loop must return or raise")
