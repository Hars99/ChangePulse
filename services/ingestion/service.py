"""Transactional public-source versioning and sync-cursor advancement."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from sqlalchemy import Engine, Select, select
from sqlalchemy.orm import Session

from app.models import IngestionJob, Source, SourceVersion, SyncCursor
from services.ingestion.domain import (
    FetchOutcome,
    IngestionError,
    NormalizedRecord,
    RateLimited,
    SourceStream,
)


class SourceAdapter(Protocol):
    """Public adapter contract used by the ingestion worker and deterministic tests."""

    def streams(self) -> tuple[SourceStream, ...]:
        """Return the configured, allowlisted source streams."""

    def fetch(self, stream: SourceStream, etag: str | None) -> FetchOutcome:
        """Fetch a stream using the stored conditional-request state."""


@dataclass(frozen=True)
class SyncResult:
    """Metadata-only outcome of a complete or interrupted worker invocation."""

    run_id: str
    streams_completed: int
    versions_created: int
    unchanged_records: int
    stale_records: int
    tombstones_created: int


@dataclass(frozen=True)
class _ApplyCounts:
    versions_created: int = 0
    unchanged_records: int = 0
    stale_records: int = 0
    tombstones_created: int = 0

    def add(self, other: _ApplyCounts) -> _ApplyCounts:
        return _ApplyCounts(
            versions_created=self.versions_created + other.versions_created,
            unchanged_records=self.unchanged_records + other.unchanged_records,
            stale_records=self.stale_records + other.stale_records,
            tombstones_created=self.tombstones_created + other.tombstones_created,
        )


class IngestionService:
    """Run public-source polling with per-stream atomic commits and safe replay."""

    def __init__(self, engine: Engine, adapter: SourceAdapter) -> None:
        self._engine = engine
        self._adapter = adapter

    def sync(self, run_id: str | None = None) -> SyncResult:
        """Persist one bounded pass; raise safely after recording upstream failure metadata."""

        effective_run_id = run_id or str(uuid.uuid4())
        self._mark_job_running(effective_run_id)
        counts = _ApplyCounts()
        completed = 0
        try:
            for stream in self._adapter.streams():
                outcome = self._adapter.fetch(stream, self._cursor_etag(stream.cursor_key))
                stream_counts = self._commit_stream(stream, outcome)
                counts = counts.add(stream_counts)
                completed += 1
        except IngestionError as error:
            self._mark_job_failed(effective_run_id, error)
            raise
        self._mark_job_succeeded(effective_run_id)
        return SyncResult(
            run_id=effective_run_id,
            streams_completed=completed,
            versions_created=counts.versions_created,
            unchanged_records=counts.unchanged_records,
            stale_records=counts.stale_records,
            tombstones_created=counts.tombstones_created,
        )

    def _cursor_etag(self, cursor_key: str) -> str | None:
        with Session(self._engine) as session:
            cursor = session.scalar(select(SyncCursor).where(SyncCursor.source_group == cursor_key))
            if cursor is None or cursor.cursor_json is None:
                return None
            value = cursor.cursor_json.get("etag")
            return value if isinstance(value, str) else None

    def _commit_stream(self, stream: SourceStream, outcome: FetchOutcome) -> _ApplyCounts:
        observed_at = datetime.now(UTC)
        with Session(self._engine) as session:
            try:
                counts = _ApplyCounts()
                if not outcome.not_modified:
                    for record in outcome.records:
                        counts = counts.add(_apply_record(session, record, observed_at))
                cursor = session.scalar(
                    select(SyncCursor)
                    .where(SyncCursor.source_group == stream.cursor_key)
                    .with_for_update()
                )
                cursor_data: dict[str, object] = {"etag": outcome.etag} if outcome.etag else {}
                if cursor is None:
                    session.add(
                        SyncCursor(
                            source_group=stream.cursor_key,
                            cursor_json=cursor_data,
                            last_attempt_at=observed_at,
                            last_success_at=observed_at,
                            status="synced",
                            last_error=None,
                        )
                    )
                else:
                    cursor.cursor_json = cursor_data
                    cursor.last_attempt_at = observed_at
                    cursor.last_success_at = observed_at
                    cursor.status = "synced"
                    cursor.last_error = None
                session.commit()
                return counts
            except Exception:
                session.rollback()
                raise

    def _mark_job_running(self, run_id: str) -> None:
        with Session(self._engine) as session:
            job = session.scalar(select(IngestionJob).where(IngestionJob.event_key == run_id))
            if job is None:
                job = IngestionJob(
                    source_key="configured-public-sources",
                    event_key=run_id,
                    attempts=0,
                )
                session.add(job)
            job.status = "running"
            job.attempts += 1
            job.next_attempt_at = None
            job.error_code = None
            session.commit()

    def _mark_job_succeeded(self, run_id: str) -> None:
        with Session(self._engine) as session:
            job = session.scalar(select(IngestionJob).where(IngestionJob.event_key == run_id))
            if job is not None:
                job.status = "succeeded"
                job.error_code = None
                job.next_attempt_at = None
                session.commit()

    def _mark_job_failed(self, run_id: str, error: IngestionError) -> None:
        with Session(self._engine) as session:
            job = session.scalar(select(IngestionJob).where(IngestionJob.event_key == run_id))
            if job is not None:
                job.status = "retry_wait" if isinstance(error, RateLimited) else "failed"
                job.error_code = error.error_code
                job.next_attempt_at = error.retry_at if isinstance(error, RateLimited) else None
                session.commit()


def _apply_record(
    session: Session, record: NormalizedRecord, observed_at: datetime
) -> _ApplyCounts:
    """Stage one newer source version or reject replay, stale, and unsafe delete events."""

    source = session.scalar(_source_by_natural_key(record))
    if record.action == "delete" and not record.deletion_confirmed:
        return _ApplyCounts(unchanged_records=1)
    if source is None:
        if record.action == "delete":
            return _ApplyCounts(unchanged_records=1)
        source = Source(
            source_type=record.source_type,
            owner=record.owner,
            collection=record.collection,
            upstream_id=record.upstream_id,
            canonical_url=record.canonical_url,
            title=record.title,
            visibility="public",
        )
        session.add(source)
        session.flush()

    # A default branch may be force-pushed to an older commit. Its commit date
    # is not the time the branch pointer changed, so observed order governs it.
    observation_ordered = (
        record.source_type == "github_default_branch"
        or record.source_type.startswith("github_code_")
    )
    ordering = (
        (SourceVersion.observed_at.desc(),)
        if observation_ordered
        else (SourceVersion.source_updated_at.desc(), SourceVersion.observed_at.desc())
    )
    latest = session.scalar(
        select(SourceVersion)
        .where(SourceVersion.source_id == source.id)
        .order_by(*ordering)
        .limit(1)
        .with_for_update()
    )
    if latest is not None:
        if latest.content_hash == record.content_hash and latest.is_deleted == (
            record.action == "delete"
        ):
            return _ApplyCounts(unchanged_records=1)
        if not observation_ordered:
            if record.source_updated_at < latest.source_updated_at:
                return _ApplyCounts(stale_records=1)
            if record.source_updated_at == latest.source_updated_at:
                return _ApplyCounts(unchanged_records=1)

    active = session.scalar(
        select(SourceVersion)
        .where(SourceVersion.source_id == source.id, SourceVersion.is_current.is_(True))
        .with_for_update()
    )
    if active is not None:
        active.is_current = False
    source.canonical_url = record.canonical_url
    source.title = record.title
    # A previous commit may become HEAD again after a force push. Preserve
    # each observed pointer transition despite the version uniqueness rule.
    stored_version = (
        f"{record.upstream_version}@{observed_at.isoformat()}"
        if observation_ordered
        else record.upstream_version
    )
    session.add(
        SourceVersion(
            source_id=source.id,
            upstream_version=stored_version,
            content_hash=record.content_hash,
            body=record.body,
            title=record.title,
            canonical_url=record.canonical_url,
            source_updated_at=record.source_updated_at,
            observed_at=observed_at,
            indexed_at=None,
            is_current=True,
            is_deleted=record.action == "delete",
        )
    )
    return _ApplyCounts(
        versions_created=1,
        tombstones_created=1 if record.action == "delete" else 0,
    )


def _source_by_natural_key(record: NormalizedRecord) -> Select[Source]:
    """Select one source through its stable public upstream natural key."""

    return select(Source).where(
        Source.source_type == record.source_type,
        Source.owner == record.owner,
        Source.collection == record.collection,
        Source.upstream_id == record.upstream_id,
    )
