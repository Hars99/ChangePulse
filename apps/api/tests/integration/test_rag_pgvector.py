"""Focused pgvector history, deletion, and atomic indexing checks."""

import hashlib
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic.config import Config
from pytest import MonkeyPatch
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

from alembic import command
from app.models import Source, SourceVersion
from packages.rag.core import Indexer, Retriever, SearchMode


@pytest.mark.integration
def test_explicit_release_change_uses_exact_release(rag_engine: Engine) -> None:
    """A navigation match must not displace the requested release record."""

    at = datetime(2026, 2, 1, tzinfo=UTC)
    with Session(rag_engine) as session:
        release = Source(
            source_type="github_release",
            owner="fastapi",
            collection="fastapi",
            upstream_id="0.160.0",
            canonical_url="https://example.test/0.160.0",
            title="0.160.0",
            visibility="public",
        )
        docs = Source(
            source_type="official_documentation",
            owner="fastapi",
            collection="official-docs",
            upstream_id="notes",
            canonical_url="https://example.test/notes",
            title="FastAPI release notes",
            visibility="public",
        )
        session.add_all([release, docs])
        session.flush()
        version = _version(session, release, "Parameter models apply extra to all fields.", at)
        expected = str(version.id)
        _version(session, docs, "FastAPI 0.160.0 changed breaking changes release notes", at)
        session.commit()
    Indexer(rag_engine, _vector).index_pending()
    retriever = Retriever(rag_engine, _vector)
    for mode in ("lexical", "dense", "hybrid"):
        hits = retriever.search_for_answer("What changed in FastAPI 0.160.0?", mode, 5, None)
        assert [hit.source_version_id for hit in hits] == [expected]
        assert not retriever.search_for_answer("What changed in FastAPI 9.99.0?", mode, 5, None)
        assert not retriever.search_for_answer(
            "What changed in FastAPI 0.160.0?", mode, 5, None, ("fastapi/official-docs",)
        )


@pytest.mark.integration
def test_php_release_question_uses_only_exact_scoped_record(rag_engine: Engine) -> None:
    at = datetime(2026, 2, 1, tzinfo=UTC)
    with Session(rag_engine) as session:
        release = Source(
            source_type="github_release",
            owner="php",
            collection="php-src",
            upstream_id="upstream-id",
            canonical_url="https://example.test/php-release",
            title="PHP 8.6.1",
            visibility="public",
        )
        session.add(release)
        session.flush()
        version = _version(session, release, "Specific PHP release evidence", at)
        expected = str(version.id)
        session.commit()
    Indexer(rag_engine, _vector).index_pending()
    retriever = Retriever(rag_engine, _vector)
    for mode in ("lexical", "dense", "hybrid"):
        assert [
            hit.source_version_id
            for hit in retriever.search_for_answer(
                "What changed in PHP 8.6.1?", mode, 5, None, ("php/php-src",)
            )
        ] == [expected]
        assert not retriever.search_for_answer(
            "What changed in PHP 8.6.2?", mode, 5, None, ("php/php-src",)
        )
        assert not retriever.search_for_answer(
            "What changed in PHP 8.6.1?", mode, 5, None, ("fastapi/fastapi",)
        )
        assert not retriever.search_for_answer(
            "Compare PHP 8.6.1 and PHP 8.6.2", mode, 5, None, ("php/php-src",)
        )


@pytest.mark.integration
def test_exact_symbol_answer_respects_repository_version_and_deletion(rag_engine: Engine) -> None:
    """An exact PHP symbol must outrank broad matches without leaking FastAPI evidence."""

    at = datetime(2026, 2, 1, tzinfo=UTC)
    edit = at + timedelta(hours=1)
    deletion = edit + timedelta(hours=1)
    with Session(rag_engine) as session:
        php = Source(
            source_type="github_code_c",
            owner="php",
            collection="php-src",
            upstream_id="Zend/zend_hash.c",
            title="Zend/zend_hash.c",
            canonical_url="https://github.com/php/php-src/blob/" + "a" * 40 + "/Zend/zend_hash.c",
            visibility="public",
        )
        fastapi = Source(
            source_type="github_code_python",
            owner="fastapi",
            collection="fastapi",
            upstream_id="fastapi/example.py",
            title="fastapi/example.py",
            canonical_url=(
                "https://github.com/fastapi/fastapi/blob/" + "a" * 40 + "/fastapi/example.py"
            ),
            visibility="public",
        )
        session.add_all((php, fastapi))
        session.flush()
        php_id = php.id
        old = _version(session, php, "ZEND_API void * zend_hash_find(int key) { return 0; }", at)
        old_pk = old.id
        old_id = str(old.id)
        _version(session, fastapi, "def zend_hash_find():\n    return 'unrelated'\n", at)
        session.commit()
    Indexer(rag_engine, _vector).index_pending()
    retriever = Retriever(rag_engine, _vector)
    scope = ("php/php-src",)
    for mode in ("lexical", "dense", "hybrid"):
        hits = retriever.search_for_answer("What does zend_hash_find do?", mode, 5, None, scope)
        assert [hit.source_version_id for hit in hits] == [old_id]
        assert hits[0].locator.startswith("symbol:zend_hash_find:line:")
        assert not retriever.search_for_answer("What does missing_symbol do?", mode, 5, None, scope)
        assert not retriever.search_for_answer(
            "What does zend_hash_find do?", mode, 5, None, ("fastapi/official-docs",)
        )
    with Session(rag_engine) as session:
        previous = session.get(SourceVersion, old_pk)
        assert previous is not None
        previous.is_current = False
        php_source = session.get(Source, php_id)
        assert php_source is not None
        newer = _version(
            session, php_source, "ZEND_API void * zend_hash_find(int key) { return key; }", edit
        )
        new_pk = newer.id
        new_id = str(newer.id)
        session.commit()
    # Keep the last published version searchable while its replacement is
    # staged. A failed index must never expose a partially searchable edit.
    for mode in ("lexical", "dense", "hybrid"):
        assert [
            hit.source_version_id
            for hit in retriever.search_for_answer(
                "What does zend_hash_find do?", mode, 5, None, scope
            )
        ] == [old_id]
    Indexer(rag_engine, _vector).index_pending()
    for mode in ("lexical", "dense", "hybrid"):
        assert [
            hit.source_version_id
            for hit in retriever.search_for_answer(
                "What does zend_hash_find do?", mode, 5, None, scope
            )
        ] == [new_id]
        assert [
            hit.source_version_id
            for hit in retriever.search_for_answer(
                "What does zend_hash_find do?", mode, 5, at + timedelta(minutes=1), scope
            )
        ] == [old_id]
    with Session(rag_engine) as session:
        previous = session.get(SourceVersion, new_pk)
        assert previous is not None
        previous.is_current = False
        php_source = session.get(Source, php_id)
        assert php_source is not None
        _version(session, php_source, "", deletion, deleted=True)
        session.commit()
    for mode in ("lexical", "dense", "hybrid"):
        assert not retriever.search_for_answer("What does zend_hash_find do?", mode, 5, None, scope)
        assert not retriever.search_for_answer(
            "What does zend_hash_find do?", mode, 5, deletion + timedelta(minutes=1), scope
        )


def _vector(_: str) -> list[float]:
    return [0.01] * 384


@pytest.fixture
def rag_engine(
    integration_database_url: str, monkeypatch: MonkeyPatch
) -> Generator[Engine, None, None]:
    monkeypatch.setenv("CHANGE_PULSE_DATABASE_URL", integration_database_url)
    command.upgrade(Config(str(Path(__file__).parents[2] / "alembic.ini")), "head")
    engine = create_engine(integration_database_url)
    with engine.begin() as c:
        c.execute(
            text("TRUNCATE chunks, ingestion_jobs, sync_cursors, source_versions, sources CASCADE")
        )
    yield engine
    engine.dispose()


def _version(
    session: Session,
    source: Source,
    body: str,
    at: datetime,
    current: bool = True,
    deleted: bool = False,
) -> SourceVersion:
    value = SourceVersion(
        source_id=source.id,
        upstream_version=at.isoformat(),
        content_hash=hashlib.sha256(body.encode("utf-8")).hexdigest(),
        body=body,
        source_updated_at=at,
        observed_at=at,
        is_current=current,
        is_deleted=deleted,
    )
    session.add(value)
    session.flush()
    return value


@pytest.mark.integration
def test_targeted_code_reindex_keeps_old_chunks_until_commit(rag_engine: Engine) -> None:
    """A failed code parser rebuild leaves the previous searchable set intact."""

    at = datetime(2026, 3, 1, tzinfo=UTC)
    with Session(rag_engine) as session:
        source = Source(
            source_type="github_code_python",
            owner="fastapi",
            collection="fastapi",
            upstream_id="fastapi/example.py",
            canonical_url="https://github.com/fastapi/fastapi/blob/"
            + "a" * 40
            + "/fastapi/example.py",
            title="fastapi/example.py",
            visibility="public",
        )
        session.add(source)
        session.flush()
        version = _version(session, source, "def stable():\n    return 1\n", at)
        version.canonical_url = source.canonical_url
        session.commit()

    indexer = Indexer(rag_engine, _vector)
    assert indexer.index_pending() == 1
    with rag_engine.connect() as connection:
        before = connection.execute(text("SELECT id FROM chunks")).scalars().all()
        indexed_before = connection.execute(
            text("SELECT indexed_at FROM source_versions")
        ).scalar_one()

    with pytest.raises(RuntimeError, match="interruption"):
        indexer.reindex_current_code(fail_after_chunks=0)
    with rag_engine.connect() as connection:
        assert connection.execute(text("SELECT id FROM chunks")).scalars().all() == before
        assert (
            connection.execute(text("SELECT indexed_at FROM source_versions")).scalar_one()
            == indexed_before
        )

    assert indexer.reindex_current_code() == 1
    with rag_engine.connect() as connection:
        after = connection.execute(text("SELECT id FROM chunks")).scalars().all()
    assert len(after) == len(before) == 1
    assert after != before


@pytest.mark.integration
def test_history_deletion_and_atomic_indexing(rag_engine: Engine) -> None:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    edit = start + timedelta(hours=1)
    deleted = edit + timedelta(hours=1)
    with Session(rag_engine) as s:
        source = Source(
            source_type="fixture",
            owner="fastapi",
            collection="fastapi",
            upstream_id="history",
            canonical_url="https://example.test/history",
            title="FastAPI 0.160.0",
            visibility="public",
        )
        s.add(source)
        s.flush()
        a = _version(s, source, "alpha release evidence", start)
        a_id = a.id
        s.commit()
    Indexer(rag_engine, _vector).index_pending()
    with Session(rag_engine) as s:
        indexed_a = s.get(SourceVersion, a_id)
        assert indexed_a is not None
        indexed_a.is_current = False
        loaded_source = s.get(Source, indexed_a.source_id)
        assert loaded_source is not None
        b = _version(s, loaded_source, "beta release evidence", edit)
        b_id = b.id
        s.commit()
    Indexer(rag_engine, _vector).index_pending()
    retriever = Retriever(rag_engine, _vector)
    metadata_aware = retriever.search("FastAPI 0.160.0 release", "lexical", 1, None)
    assert str(metadata_aware[0].source_version_id) == str(b_id)
    assert isinstance(metadata_aware[0].chunk_id, str)
    assert isinstance(metadata_aware[0].source_id, str)
    assert isinstance(metadata_aware[0].source_version_id, str)
    modes: tuple[SearchMode, ...] = ("lexical", "dense", "hybrid")
    for mode in modes:
        assert str(retriever.search("release", mode, 1, None)[0].source_version_id) == str(b_id)
        assert str(
            retriever.search("release", mode, 1, start + timedelta(minutes=1))[0].source_version_id
        ) == str(a_id)
    with Session(rag_engine) as s:
        indexed_b = s.get(SourceVersion, b_id)
        assert indexed_b is not None
        indexed_b.is_current = False
        loaded_source = s.get(Source, indexed_b.source_id)
        assert loaded_source is not None
        _version(s, loaded_source, "", deleted, deleted=True)
        s.commit()
    for mode in modes:
        assert not retriever.search("release", mode, 1, None)
        assert str(
            retriever.search("release", mode, 1, edit + timedelta(minutes=1))[0].source_version_id
        ) == str(b_id)
    with Session(rag_engine) as s:
        source = Source(
            source_type="fixture",
            owner="fastapi",
            collection="fastapi",
            upstream_id="interrupt",
            canonical_url="https://example.test/interruption",
            title="Interrupt",
            visibility="public",
        )
        s.add(source)
        s.flush()
        interrupted = _version(s, source, "word " * 200, deleted + timedelta(hours=1))
        interrupted_id = interrupted.id
        s.commit()
    with pytest.raises(RuntimeError):
        Indexer(rag_engine, _vector).index_pending(fail_after_chunks=1)
    with Session(rag_engine) as s:
        stored_interrupted = s.get(SourceVersion, interrupted_id)
        assert stored_interrupted is not None
        assert stored_interrupted.indexed_at is None
        assert (
            s.execute(
                text("SELECT count(*) FROM chunks WHERE source_version_id = :id"),
                {"id": interrupted_id},
            ).scalar()
            == 0
        )
    assert Indexer(rag_engine, _vector).index_pending() == 1
    with Session(rag_engine) as s:
        stored_interrupted = s.get(SourceVersion, interrupted_id)
        assert stored_interrupted is not None
        assert stored_interrupted.indexed_at is not None
        assert (
            s.execute(
                text("SELECT count(*) FROM chunks WHERE source_version_id = :id"),
                {"id": interrupted_id},
            ).scalar()
            == 2
        )


@pytest.mark.integration
def test_hybrid_keeps_dense_candidates_without_lexical_match_and_applies_scope(
    rag_engine: Engine,
) -> None:
    """RRF must not turn a dense-only public result into an artificial abstention."""

    timestamp = datetime(2026, 2, 1, tzinfo=UTC)
    with Session(rag_engine) as session:
        fastapi = Source(
            source_type="github_release",
            owner="fastapi",
            collection="fastapi",
            upstream_id="dense-only",
            canonical_url="https://example.test/fastapi",
            title="Release evidence",
            visibility="public",
        )
        pydantic = Source(
            source_type="official_documentation",
            owner="pydantic",
            collection="official-docs",
            upstream_id="excluded",
            canonical_url="https://example.test/pydantic",
            title="Pydantic evidence",
            visibility="public",
        )
        session.add_all((fastapi, pydantic))
        session.flush()
        fastapi_version = _version(session, fastapi, "documented release behavior", timestamp)
        fastapi_version_id = str(fastapi_version.id)
        _version(session, pydantic, "separate documentation behavior", timestamp)
        session.commit()
    Indexer(rag_engine, _vector).index_pending()
    retriever = Retriever(rag_engine, _vector)
    scope = ("fastapi/fastapi",)

    assert not retriever.search("unmatchedlexicaltoken", "lexical", 5, None, scope)
    dense = retriever.search("unmatchedlexicaltoken", "dense", 5, None, scope)
    hybrid = retriever.search("unmatchedlexicaltoken", "hybrid", 5, None, scope)

    assert [result.source_version_id for result in dense] == [fastapi_version_id]
    assert [result.source_version_id for result in hybrid] == [fastapi_version_id]


@pytest.mark.integration
def test_lexical_matches_title_only_version_when_question_has_extra_words(
    rag_engine: Engine,
) -> None:
    """Natural-language verbs must not exclude an indexed release-title identifier."""

    timestamp = datetime(2026, 2, 1, tzinfo=UTC)
    with Session(rag_engine) as session:
        source = Source(
            source_type="github_release",
            owner="fastapi",
            collection="fastapi",
            upstream_id="0.165.0",
            canonical_url="https://example.test/releases/0.165.0",
            title="0.165.0",
            visibility="public",
        )
        session.add(source)
        session.flush()
        version = _version(session, source, "Independent release record", timestamp)
        version_id = str(version.id)
        session.commit()
    Indexer(rag_engine, _vector).index_pending()

    result = Retriever(rag_engine, _vector).search(
        "What is documented in FastAPI 0.165.0?", "lexical", 5, None, ("fastapi/fastapi",)
    )

    assert [item.source_version_id for item in result] == [version_id]


@pytest.mark.integration
def test_rebuild_reindexes_heading_citations_without_changing_canonical_source(
    rag_engine: Engine,
) -> None:
    """Derived chunk rebuilds preserve source URLs while refreshing source-aware locators."""

    timestamp = datetime(2026, 2, 2, tzinfo=UTC)
    canonical_url = "https://example.test/changelog"
    with Session(rag_engine) as session:
        source = Source(
            source_type="official_documentation",
            owner="fastapi",
            collection="official-docs",
            upstream_id="changelog",
            canonical_url=canonical_url,
            title="Changelog",
            visibility="public",
        )
        session.add(source)
        session.flush()
        _version(session, source, "# Changes\nDocumented improvement", timestamp)
        session.commit()
    indexer = Indexer(rag_engine, _vector)
    assert indexer.index_pending() == 1
    assert indexer.rebuild_all() == 1

    result = Retriever(rag_engine, _vector).search("improvement", "lexical", 1, None)

    assert result[0].canonical_url == canonical_url
    assert result[0].locator == "heading:changes"
