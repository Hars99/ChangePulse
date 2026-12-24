"""Dataset-driven retrieval, generation, freshness, and persistence evaluation."""

from __future__ import annotations

import hashlib
import json
import math
import statistics
import time
import uuid
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.config import PUBLIC_SOURCE_SCOPES
from app.models import EvaluationCaseResult, EvaluationRun
from packages.rag.core import (
    Evidence,
    GeneratedAnswer,
    Generator,
    ProviderFailure,
    Retriever,
    SearchMode,
)

GenerationProvider = Literal["none", "echo", "groq"]
DEFAULT_DATASET_PATH = Path(__file__).parent / "datasets" / "fastapi_public_v1.jsonl"


@dataclass(frozen=True)
class EvaluationCase:
    """One fixed human-reviewed public-corpus case independent of predictions."""

    case_id: str
    question: str
    source_scopes: tuple[str, ...]
    gold_source_version_ids: tuple[str, ...]
    gold_chunk_ids: tuple[str, ...]
    expected_facts: tuple[str, ...]
    answerable: bool
    category: str
    as_of: datetime | None
    generation_selected: bool


@dataclass(frozen=True)
class CaseOutcome:
    """Metadata-only outcome; intentionally does not store question text or answer text."""

    case_id: str
    mode: str
    answerable: bool
    retrieved_chunk_ids: tuple[str, ...]
    retrieved_source_version_ids: tuple[str, ...]
    recall_at_5: float | None
    reciprocal_rank: float | None
    citation_valid: bool | None
    citation_support: bool | None
    answer_relevant: bool | None
    unsupported_claims: bool | None
    abstained: bool | None
    answer_hash: str | None
    answer_length: int | None
    latency_ms: int
    token_usage: dict[str, object] | None
    failure_code: str | None


@dataclass(frozen=True)
class EvaluationReport:
    """Serializable report for CLI export and future read-only dashboard views."""

    run_id: str
    dataset_version: str
    dataset_hash: str
    corpus_snapshot_hash: str
    configuration: dict[str, object]
    aggregate: dict[str, object]
    outcomes: tuple[CaseOutcome, ...]

    def to_json(self) -> str:
        return json.dumps(
            {
                "run_id": self.run_id,
                "dataset_version": self.dataset_version,
                "dataset_hash": self.dataset_hash,
                "corpus_snapshot_hash": self.corpus_snapshot_hash,
                "configuration": self.configuration,
                "aggregate": self.aggregate,
                "outcomes": [asdict(outcome) for outcome in self.outcomes],
            },
            default=_json_default,
            sort_keys=True,
        )


def load_dataset(path: Path = DEFAULT_DATASET_PATH) -> tuple[str, tuple[EvaluationCase, ...], str]:
    """Load a versioned JSONL dataset and reject unknown source scopes or duplicate IDs."""

    raw = path.read_bytes()
    cases: list[EvaluationCase] = []
    for line_number, line in enumerate(raw.decode("utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
            source_scopes = tuple(value["source_scopes"])
            if not source_scopes or not set(source_scopes) <= PUBLIC_SOURCE_SCOPES:
                raise ValueError("unknown source scope")
            as_of_raw = value.get("as_of")
            cases.append(
                EvaluationCase(
                    case_id=str(value["case_id"]),
                    question=str(value["question"]),
                    source_scopes=source_scopes,
                    gold_source_version_ids=tuple(
                        str(item) for item in value["gold_source_version_ids"]
                    ),
                    gold_chunk_ids=tuple(str(item) for item in value["gold_chunk_ids"]),
                    expected_facts=tuple(str(item) for item in value["expected_facts"]),
                    answerable=bool(value["answerable"]),
                    category=str(value["category"]),
                    as_of=datetime.fromisoformat(as_of_raw) if as_of_raw else None,
                    generation_selected=bool(value.get("generation_selected", False)),
                )
            )
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
            raise ValueError(f"invalid dataset row {line_number}") from error
    if len(cases) != 40 or len({case.case_id for case in cases}) != len(cases):
        raise ValueError("dataset must contain exactly 40 uniquely identified cases")
    version = path.stem
    return version, tuple(cases), hashlib.sha256(raw).hexdigest()


class EvaluationRunner:
    """Run reproducible retrieval and optional provider evaluation over fixed gold cases."""

    def __init__(
        self,
        engine: Engine,
        retriever: Retriever,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self._engine = engine
        self._retriever = retriever
        self._sleeper = sleeper

    def run(
        self,
        dataset_path: Path = DEFAULT_DATASET_PATH,
        generation_provider: GenerationProvider = "none",
        generator: Generator | None = None,
        generation_concurrency: int = 1,
    ) -> EvaluationReport:
        """Evaluate retrieval plus explicitly selected generation without provider fallback."""

        if generation_provider == "none" and generator is not None:
            raise ValueError("generator requires an explicit generation provider")
        if generation_provider != "none" and generator is None:
            raise ValueError("explicit generation provider is not configured")
        if not 1 <= generation_concurrency <= 4:
            raise ValueError("generation concurrency must be between 1 and 4")
        version, cases, dataset_hash = load_dataset(dataset_path)
        snapshot_hash = self._corpus_snapshot_hash()
        configuration: dict[str, object] = {
            "top_k": 5,
            "modes": ["lexical", "dense", "hybrid"],
            "embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
            "generation_provider": generation_provider,
            "generation_concurrency": (
                generation_concurrency if generation_provider != "none" else 0
            ),
            "generation_usage": "provider usage unavailable through the current Generator contract",
        }
        run_id = str(uuid.uuid4())
        modes: tuple[SearchMode, ...] = ("lexical", "dense", "hybrid")
        retrieval_outcomes = tuple(
            self._retrieve_case(case, mode)
            for mode in modes
            for case in cases
        )
        generation_outcomes: tuple[CaseOutcome, ...] = ()
        if generator is not None:
            selected = tuple(case for case in cases if case.generation_selected)

            def evaluate_selected(case: EvaluationCase) -> CaseOutcome:
                return self._generate_case(case, generator, generation_provider)

            with ThreadPoolExecutor(max_workers=generation_concurrency) as executor:
                generation_outcomes = tuple(executor.map(evaluate_selected, selected))
        outcomes = retrieval_outcomes + generation_outcomes
        aggregate = self._aggregate(outcomes, cases)
        report = EvaluationReport(
            run_id,
            version,
            dataset_hash,
            snapshot_hash,
            configuration,
            aggregate,
            outcomes,
        )
        self._persist(report)
        return report

    def _retrieve_case(self, case: EvaluationCase, mode: SearchMode) -> CaseOutcome:
        started = time.perf_counter()
        evidence = self._retriever.search(case.question, mode, 5, case.as_of, case.source_scopes)
        latency_ms = _elapsed_ms(started)
        chunk_ids = tuple(item.chunk_id for item in evidence)
        version_ids = tuple(item.source_version_id for item in evidence)
        recall, reciprocal_rank = _retrieval_metrics(case, evidence)
        return CaseOutcome(
            case.case_id,
            mode,
            case.answerable,
            chunk_ids,
            version_ids,
            recall,
            reciprocal_rank,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            latency_ms,
            None,
            None,
        )

    def _generate_case(
        self, case: EvaluationCase, generator: Generator, provider: GenerationProvider
    ) -> CaseOutcome:
        started = time.perf_counter()
        evidence = self._retriever.search(
            case.question, "hybrid", 5, case.as_of, case.source_scopes
        )
        try:
            generated = self._generate_with_retry(case.question, evidence, generator)
            citation_ids = set(generated.citation_chunk_ids)
            retrieved_ids = {item.chunk_id for item in evidence}
            citation_valid = citation_ids <= retrieved_ids and (
                generated.abstain or bool(citation_ids)
            )
            cited_versions = {
                item.source_version_id for item in evidence if item.chunk_id in citation_ids
            }
            # This is evidence-set support, not a semantic claim judgement.  A cited
            # gold version is necessary but cannot prove every answer sentence.
            citation_support = (
                citation_valid and cited_versions <= set(case.gold_source_version_ids)
                if case.answerable and not generated.abstain
                else generated.abstain == (not case.answerable)
            )
            # Relevance and unsupported-claim labels remain reviewable nullable
            # fields.  Do not turn string overlap or a valid URL into a fabricated
            # semantic-quality score.  An invented citation is the one automatic
            # unsupported-claim finding available at this boundary.
            answer_relevant = None
            unsupported_claims = True if not generated.abstain and not citation_valid else None
            return CaseOutcome(
                case.case_id,
                "generation:hybrid",
                case.answerable,
                tuple(item.chunk_id for item in evidence),
                tuple(item.source_version_id for item in evidence),
                None,
                None,
                citation_valid,
                citation_support,
                answer_relevant,
                unsupported_claims,
                generated.abstain,
                hashlib.sha256(generated.answer.encode("utf-8")).hexdigest(),
                len(generated.answer),
                _elapsed_ms(started),
                _usage_metadata(provider),
                None,
            )
        except ProviderFailure as error:
            return CaseOutcome(
                case.case_id,
                "generation:hybrid",
                case.answerable,
                tuple(item.chunk_id for item in evidence),
                tuple(item.source_version_id for item in evidence),
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                _elapsed_ms(started),
                _usage_metadata(provider),
                error.category,
            )

    def _generate_with_retry(
        self, question: str, evidence: list[Evidence], generator: Generator
    ) -> GeneratedAnswer:
        """Retry a provider rate limit once with bounded backoff; never substitute providers."""

        for attempt in range(2):
            try:
                return generator.generate(question, evidence)
            except ProviderFailure as error:
                if error.upstream_status != 429 or attempt == 1:
                    raise
                self._sleeper(0.25 * (attempt + 1))
        raise AssertionError("unreachable bounded provider retry")

    def _aggregate(
        self, outcomes: Sequence[CaseOutcome], cases: Sequence[EvaluationCase]
    ) -> dict[str, object]:
        aggregate: dict[str, object] = {
            "dataset_case_count": len(cases),
            "answerable_case_count": sum(case.answerable for case in cases),
            "unanswerable_case_count": sum(not case.answerable for case in cases),
            "freshness": self._freshness_metrics(),
            "retrieval": {},
            "generation": {},
        }
        retrieval = aggregate["retrieval"]
        assert isinstance(retrieval, dict)
        for mode in ("lexical", "dense", "hybrid"):
            mode_outcomes = [outcome for outcome in outcomes if outcome.mode == mode]
            answerable = [outcome for outcome in mode_outcomes if outcome.answerable]
            unanswerable = [outcome for outcome in mode_outcomes if not outcome.answerable]
            retrieval[mode] = {
                "answerable_denominator": len(answerable),
                "unanswerable_denominator": len(unanswerable),
                "recall_at_5_macro": _mean(outcome.recall_at_5 for outcome in answerable),
                "mrr": _mean(outcome.reciprocal_rank for outcome in answerable),
                "latency_ms_p50": _percentile(
                    [outcome.latency_ms for outcome in mode_outcomes], 50
                ),
                "latency_ms_p95": _percentile(
                    [outcome.latency_ms for outcome in mode_outcomes], 95
                ),
                "unanswerable_with_results": sum(
                    bool(outcome.retrieved_chunk_ids) for outcome in unanswerable
                ),
            }
        generated = [outcome for outcome in outcomes if outcome.mode == "generation:hybrid"]
        if generated:
            aggregate["generation"] = {
                "selected_case_count": len(generated),
                "citation_valid_rate": _mean(outcome.citation_valid for outcome in generated),
                "gold_evidence_support_rate": _mean(
                    outcome.citation_support for outcome in generated
                ),
                "answer_relevance_reviewed_rate": _mean(
                    outcome.answer_relevant for outcome in generated
                ),
                "unsupported_claim_rate": _mean(
                    outcome.unsupported_claims for outcome in generated
                ),
                "unanswerable_abstention_rate": _mean(
                    outcome.abstained for outcome in generated if not outcome.answerable
                ),
                "latency_ms_p50": _percentile([outcome.latency_ms for outcome in generated], 50),
                "latency_ms_p95": _percentile([outcome.latency_ms for outcome in generated], 95),
                "provider_failures": sum(outcome.failure_code is not None for outcome in generated),
            }
        return aggregate

    def _corpus_snapshot_hash(self) -> str:
        with self._engine.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT source_versions.id::text, source_versions.content_hash "
                    "FROM source_versions JOIN sources ON sources.id = source_versions.source_id "
                    "WHERE sources.visibility = 'public' AND source_versions.is_current "
                    "AND NOT source_versions.is_deleted AND source_versions.indexed_at IS NOT NULL "
                    "ORDER BY source_versions.id"
                )
            ).all()
        material = "\n".join(f"{row[0]}:{row[1]}" for row in rows)
        return hashlib.sha256(material.encode("utf-8")).hexdigest()

    def _freshness_metrics(self) -> dict[str, float | int | None]:
        with self._engine.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT EXTRACT(EPOCH FROM (observed_at - source_updated_at)), "
                    "EXTRACT(EPOCH FROM (indexed_at - observed_at)) "
                    "FROM source_versions JOIN sources ON sources.id = source_versions.source_id "
                    "WHERE sources.visibility = 'public' AND indexed_at IS NOT NULL"
                )
            ).all()
        discovery = [float(row[0]) for row in rows if row[0] is not None]
        processing = [float(row[1]) for row in rows if row[1] is not None]
        return {
            "sample_count": len(rows),
            "discovery_seconds_p50": _percentile(discovery, 50),
            "discovery_seconds_p95": _percentile(discovery, 95),
            "processing_seconds_p50": _percentile(processing, 50),
            "processing_seconds_p95": _percentile(processing, 95),
        }

    def _persist(self, report: EvaluationReport) -> None:
        with Session(self._engine) as session:
            run = EvaluationRun(
                id=uuid.UUID(report.run_id),
                dataset_version=report.dataset_version,
                dataset_hash=report.dataset_hash,
                corpus_snapshot_hash=report.corpus_snapshot_hash,
                status="completed",
                configuration_json=report.configuration,
                aggregate_json=report.aggregate,
                completed_at=datetime.now(UTC),
            )
            session.add(run)
            session.flush()
            for outcome in report.outcomes:
                session.add(
                    EvaluationCaseResult(
                        run_id=run.id,
                        case_id=outcome.case_id,
                        mode=outcome.mode,
                        answerable=outcome.answerable,
                        retrieved_chunk_ids=list(outcome.retrieved_chunk_ids),
                        retrieved_source_version_ids=list(outcome.retrieved_source_version_ids),
                        recall_at_5=outcome.recall_at_5,
                        reciprocal_rank=outcome.reciprocal_rank,
                        citation_valid=outcome.citation_valid,
                        citation_support=outcome.citation_support,
                        answer_relevant=outcome.answer_relevant,
                        unsupported_claims=outcome.unsupported_claims,
                        abstained=outcome.abstained,
                        answer_hash=outcome.answer_hash,
                        answer_length=outcome.answer_length,
                        latency_ms=outcome.latency_ms,
                        token_usage_json=outcome.token_usage,
                        failure_code=outcome.failure_code,
                    )
                )
            session.commit()


def _retrieval_metrics(
    case: EvaluationCase, evidence: Sequence[Evidence]
) -> tuple[float | None, float | None]:
    if not case.answerable:
        return None, None
    expected_versions = set(case.gold_source_version_ids)
    expected_chunks = set(case.gold_chunk_ids)
    ranks = [
        index
        for index, item in enumerate(evidence[:5], start=1)
        if item.chunk_id in expected_chunks or item.source_version_id in expected_versions
    ]
    if expected_versions:
        matched = {item.source_version_id for item in evidence[:5]} & expected_versions
        recall = len(matched) / len(expected_versions)
    else:
        matched = {item.chunk_id for item in evidence[:5]} & expected_chunks
        recall = len(matched) / len(expected_chunks) if expected_chunks else 0.0
    return recall, (1 / ranks[0] if ranks else 0.0)


def _mean(values: Iterable[float | bool | None]) -> float | None:
    numeric = [float(value) for value in values if value is not None]
    return round(statistics.fmean(numeric), 6) if numeric else None


def _percentile(values: Sequence[float | int], percentile: int) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = (len(ordered) - 1) * percentile / 100
    lower, upper = math.floor(index), math.ceil(index)
    value = (
        ordered[lower]
        if lower == upper
        else ordered[lower] + (ordered[upper] - ordered[lower]) * (index - lower)
    )
    return round(float(value), 6)


def _elapsed_ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)


def _usage_metadata(provider: GenerationProvider) -> dict[str, object]:
    return {"provider": provider, "input_tokens": None, "output_tokens": None, "cost_usd": None}


def _json_default(value: object) -> object:
    if isinstance(value, datetime):
        return value.isoformat()
    raise TypeError(f"unsupported JSON value: {type(value).__name__}")
