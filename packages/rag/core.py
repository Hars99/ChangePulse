"""Local indexing, retrieval, and grounded-answer primitives."""

from __future__ import annotations

import hashlib
import math
import re
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from typing import Literal, Protocol

from sqlalchemy import Engine, text
from sqlalchemy.sql.elements import TextClause

from packages.rag.code_chunks import chunk_code

HASH_DIMENSIONS = 64
MODEL_DIMENSIONS = 384


def embed(text_value: str) -> list[float]:
    """Generate a deterministic local hashing embedding; no source data leaves the process."""

    values = [0.0] * HASH_DIMENSIONS
    for token in text_value.lower().split():
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        index = digest[0] % HASH_DIMENSIONS
        values[index] += 1.0 if digest[1] % 2 else -1.0
    length = math.sqrt(sum(value * value for value in values))
    return [value / length for value in values] if length else values


class SentenceTransformerEmbedder:
    """CPU-friendly local all-MiniLM-L6-v2 embeddings for public data indexing."""

    def __init__(self, model_name: str = "sentence-transformers/all-MiniLM-L6-v2") -> None:
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer(model_name, device="cpu")

    def embed(self, text_value: str) -> list[float]:
        vector = self._model.encode(text_value, normalize_embeddings=True).tolist()
        if len(vector) != MODEL_DIMENSIONS:
            raise RuntimeError("unexpected local embedding dimension")
        return [float(value) for value in vector]


@lru_cache
def trained_embedder() -> SentenceTransformerEmbedder:
    """Load the local CPU model once per process."""

    return SentenceTransformerEmbedder()


def vector_literal(vector: list[float]) -> str:
    """Serialize a validated local vector for PostgreSQL's vector cast."""

    return "[" + ",".join(f"{value:.8f}" for value in vector) + "]"


@dataclass(frozen=True)
class ChunkPart:
    """One source-aware chunk with a stable source-relative citation locator."""

    text: str
    locator: str


def chunk_text(body: str, size: int = 160, overlap: int = 30) -> list[str]:
    """Split plain text deterministically on words; retained for focused callers."""

    return [part.text for part in chunk_source_text(body, "plain", size, overlap)]


def chunk_source_text(
    body: str, source_type: str, size: int = 160, overlap: int = 30
) -> list[ChunkPart]:
    """Chunk docs by headings while preserving short public records as one citation unit."""

    if size <= overlap:
        raise ValueError("chunk_size_words must exceed chunk_overlap_words")
    normalized = body.strip()
    if not normalized:
        return []
    if source_type.startswith("github_code_"):
        language = source_type.removeprefix("github_code_")
        return [
            ChunkPart(part.text, part.locator) for part in chunk_code(body, language, size, overlap)
        ]
    if source_type in {"github_release", "github_issue", "github_pull_request"}:
        return _chunk_section(normalized, "record", size, overlap)
    sections = _markdown_sections(normalized)
    return [
        part
        for heading, section in sections
        for part in _chunk_section(section, f"heading:{_slug(heading)}", size, overlap)
    ]


def _markdown_sections(body: str) -> list[tuple[str, str]]:
    matches = list(re.finditer(r"(?m)^(#{1,6})\s+(.+?)\s*$", body))
    if not matches:
        return [("document", body)]
    sections: list[tuple[str, str]] = []
    if matches[0].start() > 0:
        sections.append(("document", body[: matches[0].start()].strip()))
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(body)
        sections.append((match.group(2), body[match.start() : end].strip()))
    return [(heading, value) for heading, value in sections if value]


def _chunk_section(section: str, locator: str, size: int, overlap: int) -> list[ChunkPart]:
    words = section.split()
    if len(words) <= size:
        return [ChunkPart(section, locator)]
    step = size - overlap
    return [
        ChunkPart(" ".join(words[index : index + size]), f"{locator}:part:{ordinal}")
        for ordinal, index in enumerate(range(0, len(words), step), start=1)
    ]


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-") or "section"


class Indexer:
    """Index changed current source versions atomically without rebuilding unchanged versions."""

    def __init__(
        self,
        engine: Engine,
        embedder: Callable[[str], list[float]] = embed,
        chunk_size_words: int = 160,
        chunk_overlap_words: int = 30,
    ) -> None:
        self._engine = engine
        self._embedder = embedder
        self._chunk_size_words = chunk_size_words
        self._chunk_overlap_words = chunk_overlap_words

    def index_pending(
        self, fail_after_chunks: int | None = None, include_historical: bool = False
    ) -> int:
        """Index eligible versions; an exception rolls back a whole source-version publication."""

        with self._engine.connect() as connection:
            version_ids: Sequence[object] = (
                connection.execute(
                    text(
                        "SELECT source_versions.id FROM source_versions "
                        "JOIN sources ON sources.id = source_versions.source_id "
                        "WHERE sources.visibility = 'public' AND NOT source_versions.is_deleted "
                        "AND source_versions.indexed_at IS NULL "
                        f"{' ' if include_historical else 'AND source_versions.is_current '}"
                        "ORDER BY source_versions.observed_at, source_versions.id"
                    )
                )
                .scalars()
                .all()
            )
        return self._index_versions(version_ids, fail_after_chunks)

    def reindex_current_code(self, fail_after_chunks: int | None = None) -> int:
        """Atomically replace chunks only for current public code versions."""

        with self._engine.connect() as connection:
            version_ids: Sequence[object] = (
                connection.execute(
                    text(
                        "SELECT source_versions.id FROM source_versions "
                        "JOIN sources ON sources.id = source_versions.source_id "
                        "WHERE sources.visibility = 'public' AND sources.source_type LIKE 'github_code_%' "
                        "AND source_versions.is_current AND NOT source_versions.is_deleted "
                        "ORDER BY sources.owner, sources.collection, sources.upstream_id"
                    )
                )
                .scalars()
                .all()
            )
        return self._index_versions(version_ids, fail_after_chunks)

    def _index_versions(self, version_ids: Sequence[object], fail_after_chunks: int | None) -> int:
        indexed = 0
        for version_id in version_ids:
            with self._engine.begin() as connection:
                row = (
                    connection.execute(
                        text(
                            "SELECT source_versions.body, sources.source_type FROM source_versions "
                            "JOIN sources ON sources.id = source_versions.source_id "
                            "WHERE source_versions.id = :id FOR UPDATE"
                        ),
                        {"id": version_id},
                    )
                    .mappings()
                    .one()
                )
                parts = chunk_source_text(
                    str(row["body"]),
                    str(row["source_type"]),
                    self._chunk_size_words,
                    self._chunk_overlap_words,
                )
                connection.execute(
                    text("DELETE FROM chunks WHERE source_version_id = :id"), {"id": version_id}
                )
                for ordinal, part in enumerate(parts):
                    if fail_after_chunks is not None and ordinal >= fail_after_chunks:
                        raise RuntimeError("simulated indexing interruption")
                    connection.execute(
                        text(
                            "INSERT INTO chunks (id, source_version_id, ordinal, text, embedding, tsv, token_count, citation_locator) "
                            "VALUES (:id, :version_id, :ordinal, :text, CAST(:embedding AS vector), "
                            "to_tsvector('english', :text), :tokens, :locator)"
                        ),
                        {
                            "id": str(uuid.uuid4()),
                            "version_id": version_id,
                            "ordinal": ordinal,
                            "text": part.text,
                            "embedding": vector_literal(self._embedder(part.text)),
                            "tokens": len(part.text.split()),
                            "locator": part.locator,
                        },
                    )
                connection.execute(
                    text("UPDATE source_versions SET indexed_at = :now WHERE id = :id"),
                    {"now": datetime.now(UTC), "id": version_id},
                )
            indexed += 1
        return indexed

    def rebuild_all(self) -> int:
        """Invalidate derived chunks and republish every retained public source version."""

        with self._engine.begin() as connection:
            connection.execute(text("DELETE FROM chunks"))
            connection.execute(
                text("UPDATE source_versions SET indexed_at = NULL WHERE NOT is_deleted")
            )
        return self.index_pending(include_historical=True)


@dataclass(frozen=True)
class Evidence:
    """A retrieved public chunk and server-controlled citation metadata."""

    chunk_id: str
    source_id: str
    source_version_id: str
    title: str
    canonical_url: str
    locator: str
    source_updated_at: datetime
    text: str
    score: float


SearchMode = Literal["lexical", "dense", "hybrid"]


def code_symbol_intents(question: str) -> tuple[str, ...]:
    """Return explicit code symbols; multiple names require clarification."""

    names = set(re.findall(r"\b[A-Za-z][A-Za-z0-9]*_[A-Za-z0-9_]+\b", question))
    names.update(re.findall(r"`([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)?)`", question))
    return tuple(sorted(names))


def fastapi_release_intent(question: str) -> str | None:
    """Recognize a request for changes in one explicitly named FastAPI release."""

    if not re.search(r"\bfastapi\b", question, re.IGNORECASE):
        return None
    if not re.search(
        r"\b(chang(?:e|ed|es)|breaking|release notes|new|fix(?:ed|es)?)\b", question, re.IGNORECASE
    ):
        return None
    versions = set(re.findall(r"(?<![\w.])v?(\d+\.\d+\.\d+)(?![\w.])", question, re.IGNORECASE))
    return next(iter(versions)) if len(versions) == 1 else None


def php_release_intent(question: str) -> str | None:
    """Recognize one explicitly named PHP release without guessing its version."""

    if not re.search(r"\bphp\b", question, re.IGNORECASE):
        return None
    if not re.search(
        r"\b(chang(?:e|ed|es)|breaking|release notes|new|fix(?:ed|es)?)\b",
        question,
        re.IGNORECASE,
    ):
        return None
    versions = set(re.findall(r"(?<![\w.])v?(\d+\.\d+\.\d+)(?![\w.])", question, re.IGNORECASE))
    return next(iter(versions)) if len(versions) == 1 else None


class Retriever:
    """Apply structural filters before lexical, cosine, or RRF ranking."""

    def __init__(self, engine: Engine, embedder: Callable[[str], list[float]] = embed) -> None:
        self._engine = engine
        self._embedder = embedder

    def search(
        self,
        question: str,
        mode: SearchMode,
        top_k: int,
        as_of: datetime | None,
        source_scopes: tuple[str, ...] | None = None,
    ) -> list[Evidence]:
        """Return stable-ranked evidence from public, eligible source versions only."""

        limit = max(top_k, 1)
        if mode == "lexical":
            return self._lexical(question, limit, as_of, source_scopes)
        if mode == "dense":
            return self._dense(question, limit, as_of, source_scopes)
        lexical = self._lexical(question, limit * 3, as_of, source_scopes)
        dense = self._dense(question, limit * 3, as_of, source_scopes)
        scores: dict[str, float] = {}
        values: dict[str, Evidence] = {}
        for ranking in (lexical, dense):
            for position, evidence in enumerate(ranking, start=1):
                values[evidence.chunk_id] = evidence
                scores[evidence.chunk_id] = scores.get(evidence.chunk_id, 0.0) + 1 / (60 + position)
        return [
            Evidence(**{**values[key].__dict__, "score": scores[key]})
            for key in sorted(scores, key=lambda key: (-scores[key], key))[:limit]
        ]

    def search_for_answer(
        self,
        question: str,
        mode: SearchMode,
        top_k: int,
        as_of: datetime | None,
        source_scopes: tuple[str, ...] | None = None,
    ) -> list[Evidence]:
        """Resolve explicit release or code-symbol intent before general ranking."""

        versions = set(re.findall(r"(?<![\w.])v?(\d+\.\d+\.\d+)(?![\w.])", question))
        if len(versions) > 1:
            return []
        fastapi_release = fastapi_release_intent(question)
        php_release = php_release_intent(question)
        if fastapi_release and php_release:
            return []
        if fastapi_release:
            return self._github_release(
                "fastapi", "fastapi", fastapi_release, max(top_k, 1), as_of, source_scopes
            )
        if php_release:
            return self._github_release(
                "php", "php-src", f"PHP {php_release}", max(top_k, 1), as_of, source_scopes
            )
        symbols = code_symbol_intents(question)
        if len(symbols) > 1:
            return []
        if symbols:
            return self._code_symbol(symbols[0], max(top_k, 1), as_of, source_scopes)
        return self.search(question, mode, top_k, as_of, source_scopes)

    def _code_symbol(
        self,
        symbol: str,
        limit: int,
        as_of: datetime | None,
        source_scopes: tuple[str, ...] | None,
    ) -> list[Evidence]:
        """Use indexed symbol locators with the same version and scope gates as search."""

        eligible, parameters = self._eligible(as_of)
        scope_filter, scope_parameters = self._scope_filter(source_scopes)
        parameters.update(scope_parameters)
        parameters.update({"symbol": symbol, "limit": limit})
        query = text(
            "SELECT chunks.id AS chunk_id, sources.id AS source_id, "
            "source_versions.id AS source_version_id, "
            "COALESCE(source_versions.title, sources.title) AS title, "
            "COALESCE(source_versions.canonical_url, sources.canonical_url) AS canonical_url, "
            "chunks.citation_locator AS locator, source_versions.source_updated_at, chunks.text, "
            "1.0 AS score FROM chunks JOIN source_versions ON source_versions.id = chunks.source_version_id "
            "JOIN sources ON sources.id = source_versions.source_id "
            f"WHERE sources.visibility = 'public' AND {eligible} AND {scope_filter} "
            "AND sources.source_type LIKE 'github_code_%' "
            "AND split_part(chunks.citation_locator, ':', 1) = 'symbol' "
            "AND split_part(chunks.citation_locator, ':', 2) = :symbol "
            "ORDER BY sources.owner, sources.collection, sources.upstream_id, "
            "chunks.ordinal, chunks.id LIMIT :limit"
        )
        return self._rows(query, parameters)

    def _github_release(
        self,
        owner: str,
        collection: str,
        title: str,
        limit: int,
        as_of: datetime | None,
        source_scopes: tuple[str, ...] | None,
    ) -> list[Evidence]:
        """Fetch the exact public release record, respecting all eligibility filters."""

        eligible, parameters = self._eligible(as_of)
        scope_filter, scope_parameters = self._scope_filter(source_scopes)
        parameters.update(scope_parameters)
        parameters.update(
            {"owner": owner, "collection": collection, "title": title, "limit": limit}
        )
        query = text(
            "SELECT chunks.id AS chunk_id, sources.id AS source_id, "
            "source_versions.id AS source_version_id, "
            "COALESCE(source_versions.title, sources.title) AS title, "
            "COALESCE(source_versions.canonical_url, sources.canonical_url) AS canonical_url, "
            "chunks.citation_locator AS locator, source_versions.source_updated_at, chunks.text, "
            "1.0 AS score FROM chunks JOIN source_versions ON source_versions.id = chunks.source_version_id "
            "JOIN sources ON sources.id = source_versions.source_id "
            f"WHERE sources.visibility = 'public' AND {eligible} AND {scope_filter} "
            "AND sources.owner = :owner AND sources.collection = :collection "
            "AND sources.source_type = 'github_release' "
            "AND lower(ltrim(COALESCE(source_versions.title, sources.title), 'vV')) = lower(:title) "
            "ORDER BY chunks.citation_locator ASC, chunks.id ASC LIMIT :limit"
        )
        return self._rows(query, parameters)

    def _eligible(self, as_of: datetime | None) -> tuple[str, dict[str, object]]:
        if as_of is None:
            return (
                (
                    "source_versions.id IN ("
                    "SELECT DISTINCT ON (source_id) id FROM source_versions "
                    "WHERE indexed_at IS NOT NULL OR is_deleted "
                    "ORDER BY source_id, observed_at DESC, id DESC) "
                    "AND NOT source_versions.is_deleted "
                    "AND source_versions.indexed_at IS NOT NULL"
                ),
                {},
            )
        return (
            (
                "source_versions.id IN (SELECT DISTINCT ON (source_id) id FROM source_versions "
                "WHERE source_updated_at <= :as_of ORDER BY source_id, source_updated_at DESC, observed_at DESC) "
                "AND NOT source_versions.is_deleted AND source_versions.indexed_at IS NOT NULL"
            ),
            {"as_of": as_of},
        )

    def _lexical(
        self,
        question: str,
        limit: int,
        as_of: datetime | None,
        source_scopes: tuple[str, ...] | None,
    ) -> list[Evidence]:
        eligible, parameters = self._eligible(as_of)
        scope_filter, scope_parameters = self._scope_filter(source_scopes)
        parameters.update(scope_parameters)
        parameters.update({"question": question, "limit": limit})
        # Query words are candidate terms, not an all-terms gate: natural-language
        # questions routinely include a verb absent from a concise source record.
        # Title and collection are stable source metadata, so weight them above body
        # terms while preserving the same public/version/scope filters as dense search.
        search_document = (
            "(chunks.tsv || setweight(to_tsvector('english', "
            "COALESCE(source_versions.title, sources.title)), 'A') "
            "|| setweight(to_tsvector('english', sources.collection), 'B'))"
        )
        search_query = (
            # `tsvector_to_array` already yields English-normalized lexemes.
            # Parse those lexemes with `simple` so terms such as `release` are
            # not stemmed a second time into a non-matching query token.
            "to_tsquery('simple', "
            "array_to_string(tsvector_to_array(to_tsvector('english', :question)), ' | '))"
        )
        strict_query = "plainto_tsquery('english', :question)"
        query = text(
            "SELECT chunks.id AS chunk_id, sources.id AS source_id, source_versions.id AS source_version_id, "
            "COALESCE(source_versions.title, sources.title) AS title, "
            "COALESCE(source_versions.canonical_url, sources.canonical_url) AS canonical_url, "
            "chunks.citation_locator AS locator, source_versions.source_updated_at, chunks.text, "
            f"ts_rank_cd({search_document}, {search_query}) AS score "
            "FROM chunks JOIN source_versions ON source_versions.id = chunks.source_version_id "
            "JOIN sources ON sources.id = source_versions.source_id "
            f"WHERE sources.visibility = 'public' AND {eligible} AND {scope_filter} "
            f"AND {search_document} @@ {search_query} "
            # Preserve a document that satisfies every meaningful query term before
            # considering broadened OR candidates.  This avoids regressing exact
            # lexical matches while allowing terse titles to be found.
            f"ORDER BY CASE WHEN {search_document} @@ {strict_query} THEN 1 ELSE 0 END DESC, "
            "score DESC, chunks.id ASC LIMIT :limit"
        )
        return self._rows(query, parameters)

    def _dense(
        self,
        question: str,
        limit: int,
        as_of: datetime | None,
        source_scopes: tuple[str, ...] | None,
    ) -> list[Evidence]:
        eligible, parameters = self._eligible(as_of)
        scope_filter, scope_parameters = self._scope_filter(source_scopes)
        parameters.update(scope_parameters)
        parameters.update({"embedding": vector_literal(self._embedder(question)), "limit": limit})
        query = text(
            "SELECT chunks.id AS chunk_id, sources.id AS source_id, source_versions.id AS source_version_id, "
            "COALESCE(source_versions.title, sources.title) AS title, "
            "COALESCE(source_versions.canonical_url, sources.canonical_url) AS canonical_url, "
            "chunks.citation_locator AS locator, source_versions.source_updated_at, chunks.text, "
            "(1 - (chunks.embedding <=> CAST(:embedding AS vector))) AS score "
            "FROM chunks JOIN source_versions ON source_versions.id = chunks.source_version_id "
            "JOIN sources ON sources.id = source_versions.source_id "
            f"WHERE sources.visibility = 'public' AND {eligible} AND {scope_filter} "
            "ORDER BY chunks.embedding <=> CAST(:embedding AS vector), chunks.id ASC LIMIT :limit"
        )
        return self._rows(query, parameters)

    @staticmethod
    def _scope_filter(source_scopes: tuple[str, ...] | None) -> tuple[str, dict[str, object]]:
        if source_scopes is None:
            return "TRUE", {}
        if not source_scopes:
            return "FALSE", {}
        clauses: list[str] = []
        parameters: dict[str, object] = {}
        for index, scope in enumerate(source_scopes):
            owner, collection = scope.split("/", maxsplit=1)
            clauses.append(
                f"(sources.owner = :scope_owner_{index} "
                f"AND sources.collection = :scope_collection_{index})"
            )
            parameters[f"scope_owner_{index}"] = owner
            parameters[f"scope_collection_{index}"] = collection
        return "(" + " OR ".join(clauses) + ")", parameters

    def _rows(self, query: TextClause, parameters: dict[str, object]) -> list[Evidence]:
        with self._engine.connect() as connection:
            rows = connection.execute(query, parameters).mappings().all()
        evidence: list[Evidence] = []
        for row in rows:
            value = dict(row)
            for identifier in ("chunk_id", "source_id", "source_version_id"):
                value[identifier] = str(value[identifier])
            match = re.search(r"(?:^|:)line:(\d+)-(\d+)(?:$|:)", str(value["locator"]))
            if match and "/blob/" in str(value["canonical_url"]):
                value["canonical_url"] = (
                    f"{value['canonical_url']}#L{match.group(1)}-L{match.group(2)}"
                )
            evidence.append(Evidence(**value))
        return evidence


@dataclass(frozen=True)
class GeneratedAnswer:
    answer: str
    citation_chunk_ids: tuple[str, ...]
    abstain: bool = False


class Generator(Protocol):
    def generate(self, question: str, evidence: list[Evidence]) -> GeneratedAnswer: ...


class RetrievalBackend(Protocol):
    def search(
        self,
        question: str,
        mode: SearchMode,
        top_k: int,
        as_of: datetime | None,
        source_scopes: tuple[str, ...] | None = None,
    ) -> list[Evidence]: ...


class ProviderFailure(RuntimeError):
    """A safe generation-provider failure without source or secret detail."""

    def __init__(self, category: str, upstream_status: int | None = None) -> None:
        super().__init__(category)
        self.category = category
        self.upstream_status = upstream_status


def _clarification_for_ambiguous_question(
    question: str, source_scopes: tuple[str, ...] | None
) -> str | None:
    """Ask for an entity when a short question cannot be grounded without thread context."""

    normalized = re.sub(r"\s+", " ", question.casefold()).strip().strip(" ?!.")
    if re.fullmatch(
        r"(?:please )?(?:explain|tell me)(?: a bit)? more about (?:it|this|that)",
        normalized,
    ) or re.fullmatch(r"what is (?:it|this|that)", normalized):
        return "Which release, issue, PR, or code symbol do you mean? Please name it in this repository channel."

    overview = re.fullmatch(
        r"(?:what is|tell me about|explain) (?:this |the )?([a-z][a-z0-9_-]*)",
        normalized,
    )
    if overview and source_scopes:
        subject = overview.group(1)
        repository_names = {
            name for scope in source_scopes for name in scope.casefold().split("/", maxsplit=1)
        }
        if subject in {"project", "repo", "repository"} | repository_names:
            return (
                "A general project description needs an authoritative overview source. "
                "Please ask about a specific release, issue, PR, or indexed code symbol."
            )
    return None


class AnswerService:
    """Generate only against retrieved evidence and validate citations server-side."""

    def __init__(self, retriever: RetrievalBackend, generator: Generator) -> None:
        self._retriever = retriever
        self._generator = generator

    def answer(
        self,
        question: str,
        mode: SearchMode,
        top_k: int,
        as_of: datetime | None,
        source_scopes: tuple[str, ...] | None = None,
    ) -> tuple[str, list[Evidence], bool]:
        clarification = _clarification_for_ambiguous_question(question, source_scopes)
        if clarification is not None:
            return clarification, [], True
        if isinstance(self._retriever, Retriever):
            evidence = self._retriever.search_for_answer(
                question, mode, top_k, as_of, source_scopes
            )
        else:
            evidence = self._retriever.search(question, mode, top_k, as_of, source_scopes)
        if not evidence:
            return "Insufficient public evidence is available to answer this question.", [], True
        result = self._generator.generate(question, evidence)
        allowed = {item.chunk_id for item in evidence}
        if result.abstain:
            return "Insufficient public evidence is available to answer this question.", [], True
        if (
            not result.answer
            or not set(result.citation_chunk_ids)
            or not set(result.citation_chunk_ids) <= allowed
        ):
            raise ProviderFailure("provider returned invalid citations")
        citations = [item for item in evidence if item.chunk_id in result.citation_chunk_ids]
        return result.answer, citations, False
