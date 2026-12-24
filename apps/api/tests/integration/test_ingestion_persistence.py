"""PostgreSQL checks for public-source idempotency, versioning, and safe retries."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic.config import Config
from pytest import MonkeyPatch
from sqlalchemy import Engine, create_engine, func, select, text
from sqlalchemy.orm import Session

from alembic import command
from app.models import IngestionJob, Source, SourceVersion, SyncCursor
from packages.rag.core import Indexer, Retriever
from services.ingestion.domain import (
    FetchOutcome,
    NormalizedRecord,
    SourceAction,
    SourceStream,
    UpstreamUnavailable,
)
from services.ingestion.service import IngestionService
from services.ingestion.worker import ContinuousIngestionWorker

STREAM = SourceStream("fixture:public:records", "github_releases")
SECOND_STREAM = SourceStream("fixture:public:second", "official_docs")


class FakeAdapter:
    """A deterministic adapter that can return fixtures or interrupt a stream."""

    def __init__(
        self, outcomes: dict[str, FetchOutcome | Exception], streams: tuple[SourceStream, ...]
    ) -> None:
        self._outcomes = outcomes
        self._streams = streams
        self.etags: list[str | None] = []

    def streams(self) -> tuple[SourceStream, ...]:
        return self._streams

    def fetch(self, stream: SourceStream, etag: str | None) -> FetchOutcome:
        self.etags.append(etag)
        outcome = self._outcomes[stream.cursor_key]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


@pytest.fixture
def migrated_engine(integration_database_url: str, monkeypatch: MonkeyPatch) -> Iterator[Engine]:
    """Upgrade and clear only the explicitly named Phase 01/02 test database."""

    monkeypatch.setenv("CHANGE_PULSE_DATABASE_URL", integration_database_url)
    project_root = Path(__file__).parents[2]
    command.upgrade(Config(str(project_root / "alembic.ini")), "head")
    engine = create_engine(integration_database_url)
    with engine.begin() as connection:
        connection.execute(
            text("TRUNCATE ingestion_jobs, sync_cursors, source_versions, sources CASCADE")
        )
    yield engine
    engine.dispose()


def _record(
    updated_at: datetime,
    body: str = "first public version",
    action: SourceAction = "upsert",
    deletion_confirmed: bool = False,
) -> NormalizedRecord:
    return NormalizedRecord(
        source_type="github_release",
        owner="fastapi",
        collection="fastapi",
        upstream_id="release-1",
        canonical_url="https://github.com/fastapi/fastapi/releases/tag/v1",
        title="Release 1",
        body=body,
        source_updated_at=updated_at,
        upstream_version=updated_at.isoformat(),
        action=action,
        deletion_confirmed=deletion_confirmed,
    )


def _outcome(*records: NormalizedRecord, etag: str | None = '"fixture"') -> FetchOutcome:
    return FetchOutcome(records=records, etag=etag)


def _vector(_: str) -> list[float]:
    return [0.01] * 384


@pytest.mark.integration
def test_edit_keeps_last_published_answer_until_index_retry(migrated_engine: Engine) -> None:
    first = datetime(2026, 1, 1, tzinfo=UTC)
    IngestionService(
        migrated_engine,
        FakeAdapter({STREAM.cursor_key: _outcome(_record(first, "oldonly"))}, (STREAM,)),
    ).sync("publish-old")
    indexer = Indexer(migrated_engine, _vector)
    assert indexer.index_pending() == 1
    retriever = Retriever(migrated_engine, _vector)
    scope = ("fastapi/fastapi",)
    old_id = retriever.search("oldonly", "lexical", 1, None, scope)[0].source_version_id

    IngestionService(
        migrated_engine,
        FakeAdapter(
            {
                STREAM.cursor_key: _outcome(
                    replace(_record(first + timedelta(hours=1), "newonly"), title="Renamed release")
                )
            },
            (STREAM,),
        ),
    ).sync("stage-new")
    with pytest.raises(RuntimeError, match="interruption"):
        indexer.index_pending(fail_after_chunks=0)
    pending = retriever.search("oldonly", "lexical", 5, None, scope)
    assert [item.source_version_id for item in pending] == [old_id]
    assert pending[0].title == "Release 1"
    assert not retriever.search("newonly", "lexical", 5, None, scope)

    assert indexer.index_pending() == 1
    assert not retriever.search("oldonly", "lexical", 5, None, scope)
    published = retriever.search("newonly", "lexical", 5, None, scope)
    assert len(published) == 1
    assert published[0].title == "Renamed release"


@pytest.mark.integration
def test_initial_sync_and_replay_do_not_duplicate_active_versions(migrated_engine: Engine) -> None:
    """The same committed source payload is idempotent across independent sync runs."""

    timestamp = datetime(2026, 1, 1, tzinfo=UTC)
    adapter = FakeAdapter({STREAM.cursor_key: _outcome(_record(timestamp))}, (STREAM,))

    first = IngestionService(migrated_engine, adapter).sync("replay-one")
    second = IngestionService(
        migrated_engine,
        FakeAdapter(
            {STREAM.cursor_key: _outcome(_record(timestamp + timedelta(minutes=1)))}, (STREAM,)
        ),
    ).sync("replay-two")

    with Session(migrated_engine) as session:
        assert session.scalar(select(func.count()).select_from(Source)) == 1
        assert session.scalar(select(func.count()).select_from(SourceVersion)) == 1
        assert (
            session.scalar(
                select(func.count())
                .select_from(SourceVersion)
                .where(SourceVersion.is_current.is_(True))
            )
            == 1
        )
        assert session.scalar(select(SourceVersion.indexed_at)) is None
    assert first.versions_created == 1
    assert second.versions_created == 0
    assert second.unchanged_records == 1


@pytest.mark.integration
def test_edit_delete_and_out_of_order_event_preserve_correct_current_state(
    migrated_engine: Engine,
) -> None:
    """Newer edits supersede, stale updates lose, and only confirmed deletion tombstones."""

    first_time = datetime(2026, 1, 1, tzinfo=UTC)
    edit_time = first_time + timedelta(hours=1)
    delete_time = edit_time + timedelta(hours=1)
    service = IngestionService(
        migrated_engine, FakeAdapter({STREAM.cursor_key: _outcome(_record(first_time))}, (STREAM,))
    )
    service.sync("edit-initial")
    IngestionService(
        migrated_engine,
        FakeAdapter(
            {STREAM.cursor_key: _outcome(_record(edit_time, "edited public version"))}, (STREAM,)
        ),
    ).sync("edit-newer")
    stale = IngestionService(
        migrated_engine,
        FakeAdapter({STREAM.cursor_key: _outcome(_record(first_time, "stale body"))}, (STREAM,)),
    ).sync("edit-stale")
    deleted = IngestionService(
        migrated_engine,
        FakeAdapter(
            {
                STREAM.cursor_key: _outcome(
                    _record(delete_time, action="delete", deletion_confirmed=True)
                )
            },
            (STREAM,),
        ),
    ).sync("delete-confirmed")

    with Session(migrated_engine) as session:
        versions = session.scalars(
            select(SourceVersion).order_by(SourceVersion.source_updated_at)
        ).all()
        assert len(versions) == 3
        assert [version.is_current for version in versions] == [False, False, True]
        assert versions[-1].is_deleted is True
        assert (
            session.scalar(
                select(func.count())
                .select_from(SourceVersion)
                .where(SourceVersion.is_current.is_(True), SourceVersion.is_deleted.is_(False))
            )
            == 0
        )
    assert stale.stale_records == 1
    assert deleted.tombstones_created == 1


@pytest.mark.integration
def test_unconfirmed_delete_and_interrupted_retry_do_not_corrupt_cursor_or_versions(
    migrated_engine: Engine,
) -> None:
    """Unconfirmed absence is ignored and retry safely replays only committed data."""

    timestamp = datetime(2026, 1, 1, tzinfo=UTC)
    first = IngestionService(
        migrated_engine,
        FakeAdapter(
            {
                STREAM.cursor_key: _outcome(_record(timestamp)),
                SECOND_STREAM.cursor_key: UpstreamUnavailable("fixture interruption"),
            },
            (STREAM, SECOND_STREAM),
        ),
    )
    with pytest.raises(UpstreamUnavailable):
        first.sync("interrupted-run")

    with Session(migrated_engine) as session:
        assert session.scalar(select(func.count()).select_from(SourceVersion)) == 1
        assert session.scalar(
            select(SyncCursor).where(SyncCursor.source_group == STREAM.cursor_key)
        )
        job = session.scalar(
            select(IngestionJob).where(IngestionJob.event_key == "interrupted-run")
        )
        assert job is not None and job.status == "failed"

    retry = IngestionService(
        migrated_engine,
        FakeAdapter(
            {
                STREAM.cursor_key: _outcome(_record(timestamp)),
                SECOND_STREAM.cursor_key: _outcome(),
            },
            (STREAM, SECOND_STREAM),
        ),
    ).sync("interrupted-run")
    unconfirmed = IngestionService(
        migrated_engine,
        FakeAdapter(
            {
                STREAM.cursor_key: _outcome(
                    _record(
                        timestamp + timedelta(hours=1), action="delete", deletion_confirmed=False
                    )
                )
            },
            (STREAM,),
        ),
    ).sync("unconfirmed-delete")

    with Session(migrated_engine) as session:
        current = session.scalar(select(SourceVersion).where(SourceVersion.is_current.is_(True)))
        assert current is not None and current.is_deleted is False
        assert session.scalar(select(func.count()).select_from(SourceVersion)) == 1
    assert retry.unchanged_records == 1
    assert unconfirmed.unchanged_records == 1


@pytest.mark.integration
def test_orchestrator_makes_a_committed_sync_searchable_and_replay_safe(
    migrated_engine: Engine,
) -> None:
    """One worker pass performs sync then incremental index; the next pass does not duplicate it."""

    timestamp = datetime(2026, 3, 1, tzinfo=UTC)
    adapter = FakeAdapter(
        {STREAM.cursor_key: _outcome(_record(timestamp, "searchable public release"))}, (STREAM,)
    )
    worker = ContinuousIngestionWorker(
        migrated_engine,
        IngestionService(migrated_engine, adapter),
        Indexer(migrated_engine, _vector),
        max_attempts=2,
        sleeper=lambda _: None,
    )

    first = worker.once("orchestrator-replay")
    second = worker.once("orchestrator-replay")

    assert first.sync_result is not None
    assert first.indexed_versions == 1
    assert second.sync_result is not None
    assert second.indexed_versions == 0
    evidence = Retriever(migrated_engine, _vector).search("searchable", "lexical", 1, None)
    assert evidence and evidence[0].canonical_url.endswith("/v1")


@pytest.mark.integration
def test_two_repository_streams_version_and_search_independently(migrated_engine: Engine) -> None:
    """PHP replay, edit, and confirmed removal never alter FastAPI state or scope."""

    first_time = datetime(2026, 3, 1, tzinfo=UTC)
    fastapi_stream = SourceStream("github:fastapi/fastapi:releases", "github_releases")
    php_stream = SourceStream("github:php/php-src:releases", "github_releases")

    def php_record(body: str, when: datetime, *, deleted: bool = False) -> NormalizedRecord:
        return NormalizedRecord(
            source_type="github_release",
            owner="php",
            collection="php-src",
            upstream_id="php-release-1",
            canonical_url="https://github.com/php/php-src/releases/tag/php-test",
            title="PHP test release",
            body=body,
            source_updated_at=when,
            upstream_version=when.isoformat(),
            action="delete" if deleted else "upsert",
            deletion_confirmed=deleted,
        )

    def run_php(record: NormalizedRecord, run_id: str) -> None:
        worker = ContinuousIngestionWorker(
            migrated_engine,
            IngestionService(
                migrated_engine,
                FakeAdapter({php_stream.cursor_key: _outcome(record)}, (php_stream,)),
            ),
            Indexer(migrated_engine, _vector),
            max_attempts=1,
        )
        worker.once(run_id)

    IngestionService(
        migrated_engine,
        FakeAdapter({fastapi_stream.cursor_key: _outcome(_record(first_time))}, (fastapi_stream,)),
    ).sync("fastapi-initial")
    run_php(php_record("firstonly behavior", first_time), "php-initial")
    run_php(php_record("firstonly behavior", first_time), "php-replay")
    run_php(php_record("changedonly behavior", first_time + timedelta(hours=1)), "php-edit")

    retriever = Retriever(migrated_engine, _vector)
    current = retriever.search("changedonly", "lexical", 5, None, ("php/php-src",))
    assert current and all(
        item.canonical_url.startswith("https://github.com/php/php-src/") for item in current
    )
    assert not retriever.search("firstonly", "lexical", 5, None, ("php/php-src",))
    assert not retriever.search("changedonly", "lexical", 5, None, ("fastapi/fastapi",))

    with Session(migrated_engine) as session:
        assert session.scalar(select(func.count()).select_from(SyncCursor)) == 2
        assert (
            session.scalar(
                select(func.count()).select_from(Source).where(Source.owner == "fastapi")
            )
            == 1
        )
        assert (
            session.scalar(
                select(func.count())
                .select_from(SourceVersion)
                .join(Source)
                .where(Source.owner == "php")
            )
            == 2
        )

    run_php(php_record("", first_time + timedelta(hours=2), deleted=True), "php-deleted")
    assert not retriever.search("changedonly", "lexical", 5, None, ("php/php-src",))
    assert retriever.search(
        "changedonly", "lexical", 5, first_time + timedelta(minutes=90), ("php/php-src",)
    )


@pytest.mark.integration
def test_default_branch_rewind_tracks_newly_observed_head(migrated_engine: Engine) -> None:
    """A force push to an older commit date still advances the observed branch pointer."""

    stream = SourceStream("github:php/php-src:head", "github_head")
    first_time = datetime(2026, 3, 1, tzinfo=UTC)

    def head(sha: str, when: datetime) -> NormalizedRecord:
        return NormalizedRecord(
            source_type="github_default_branch",
            owner="php",
            collection="php-src",
            upstream_id="default-branch",
            canonical_url=f"https://github.com/php/php-src/tree/{sha}",
            title=f"Default branch master at {sha[:12]}",
            body=f"Default branch: master\nCommit: {sha}",
            source_updated_at=when,
            upstream_version=sha,
        )

    for run_id, record in (
        ("head-initial", head("a" * 40, first_time + timedelta(days=1))),
        ("head-rewind", head("b" * 40, first_time)),
        ("head-replay", head("b" * 40, first_time)),
        ("head-return", head("a" * 40, first_time + timedelta(days=1))),
    ):
        IngestionService(
            migrated_engine, FakeAdapter({stream.cursor_key: _outcome(record)}, (stream,))
        ).sync(run_id)

    with Session(migrated_engine) as session:
        versions = session.scalars(select(SourceVersion).order_by(SourceVersion.observed_at)).all()
        assert len(versions) == 3
        assert [version.upstream_version[:40] for version in versions if version.is_current] == [
            "a" * 40
        ]
        assert session.scalar(select(func.count()).select_from(SyncCursor)) == 1


@pytest.mark.integration
def test_code_edit_delete_and_historical_citations_keep_commit_urls(
    migrated_engine: Engine,
) -> None:
    """A selected public file has stable line citations across version changes."""

    stream = SourceStream("github:fastapi/fastapi:code", "github_code")
    first_time = datetime(2026, 3, 1, tzinfo=UTC)
    path = "fastapi/encoders.py"

    def code_record(
        sha: str, body: str, when: datetime, *, deleted: bool = False
    ) -> NormalizedRecord:
        return NormalizedRecord(
            source_type="github_code_python",
            owner="fastapi",
            collection="fastapi",
            upstream_id=path,
            canonical_url=f"https://github.com/fastapi/fastapi/blob/{sha}/{path}",
            title=path,
            body=body,
            source_updated_at=when,
            upstream_version=sha,
            action="delete" if deleted else "upsert",
            deletion_confirmed=deleted,
        )

    def run(record: NormalizedRecord, run_id: str) -> int:
        worker = ContinuousIngestionWorker(
            migrated_engine,
            IngestionService(
                migrated_engine, FakeAdapter({stream.cursor_key: _outcome(record)}, (stream,))
            ),
            Indexer(migrated_engine, _vector),
            max_attempts=1,
        )
        return worker.once(run_id).indexed_versions

    old = code_record("a" * 40, "def oldvalue():\n    return 1\n", first_time)
    new = code_record("b" * 40, "def newvalue():\n    return 2\n", first_time + timedelta(hours=1))
    assert run(old, "code-first") == 1
    assert run(old, "code-replay") == 0
    assert run(new, "code-edit") == 1

    retriever = Retriever(migrated_engine, _vector)
    current = retriever.search("newvalue", "lexical", 5, None, ("fastapi/fastapi",))
    historical = retriever.search(
        "oldvalue", "lexical", 5, first_time + timedelta(minutes=30), ("fastapi/fastapi",)
    )
    assert len(current) == len(historical) == 1
    assert f"/blob/{'b' * 40}/{path}#L1-L2" in current[0].canonical_url
    assert f"/blob/{'a' * 40}/{path}#L1-L2" in historical[0].canonical_url
    assert current[0].source_version_id != historical[0].source_version_id
    assert not retriever.search("oldvalue", "lexical", 5, None, ("fastapi/fastapi",))

    deleted = code_record("c" * 40, "", first_time + timedelta(hours=2), deleted=True)
    assert run(deleted, "code-delete") == 0
    assert not retriever.search("newvalue", "lexical", 5, None, ("fastapi/fastapi",))
