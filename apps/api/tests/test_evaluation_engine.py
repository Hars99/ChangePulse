"""Deterministic evaluation dataset and metric regression tests."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import cast

from sqlalchemy import Engine

from packages.evaluation.engine import (
    EvaluationCase,
    EvaluationRunner,
    _retrieval_metrics,
    load_dataset,
)
from packages.rag.core import Evidence, GeneratedAnswer, ProviderFailure, Retriever


def _case(answerable: bool = True) -> EvaluationCase:
    return EvaluationCase(
        case_id="fixture",
        question="fixture question",
        source_scopes=("fastapi/fastapi",),
        gold_source_version_ids=("version-a", "version-b") if answerable else (),
        gold_chunk_ids=("chunk-a", "chunk-b") if answerable else (),
        expected_facts=("fixture",) if answerable else (),
        answerable=answerable,
        category="fixture",
        as_of=None,
        generation_selected=False,
    )


def _evidence(chunk_id: str, version_id: str) -> Evidence:
    return Evidence(
        chunk_id,
        "source",
        version_id,
        "Public fixture",
        "https://example.test/public",
        "record",
        datetime(2026, 1, 1, tzinfo=UTC),
        "untrusted fixture text",
        1.0,
    )


def test_dataset_is_fixed_at_forty_cases_with_required_coverage() -> None:
    """The checked-in gold dataset is independent from a retrieval run's predictions."""

    version, cases, digest = load_dataset()
    categories = {case.category for case in cases}

    assert version == "fastapi_public_v1"
    assert len(cases) == 40 and len(digest) == 64
    assert sum(case.generation_selected for case in cases) == 12
    assert {
        "historical",
        "multi_evidence",
        "prompt_injection",
        "unanswerable_private",
    } <= categories
    assert all(not case.gold_source_version_ids for case in cases if not case.answerable)


def test_recall_at_five_counts_each_gold_source_version_and_mrr_uses_first_rank() -> None:
    """A multi-evidence case receives partial recall, not an automatic full retrieval success."""

    recall, mrr = _retrieval_metrics(
        _case(),
        [_evidence("other", "other-version"), _evidence("chunk-a", "version-a")],
    )

    assert recall == 0.5
    assert mrr == 0.5


def test_unanswerable_case_is_excluded_from_retrieval_success_metrics() -> None:
    """Retrieved dense neighbors never make an unsupported question a retrieval success."""

    recall, mrr = _retrieval_metrics(_case(answerable=False), [_evidence("chunk-a", "version-a")])

    assert recall is None
    assert mrr is None


class _RetrieverFake:
    def search(
        self,
        question: str,
        mode: str,
        top_k: int,
        as_of: datetime | None,
        source_scopes: tuple[str, ...] | None = None,
    ) -> list[Evidence]:
        del question, mode, top_k, as_of, source_scopes
        return [_evidence("chunk-a", "version-a")]


class _InventedCitationGenerator:
    def generate(self, question: str, evidence: list[Evidence]) -> GeneratedAnswer:
        del question, evidence
        return GeneratedAnswer("unsupported", ("invented",))


def test_generation_marks_invented_citation_invalid_without_rewriting_gold_labels() -> None:
    """A provider cannot turn an invented ID or injected request into a valid cited answer."""

    runner = EvaluationRunner(cast(Engine, object()), cast(Retriever, _RetrieverFake()))
    case = _case()
    outcome = runner._generate_case(case, _InventedCitationGenerator(), "echo")

    assert outcome.citation_valid is False
    assert outcome.citation_support is False
    assert outcome.answer_relevant is None
    assert outcome.unsupported_claims is True


class _RateLimitedThenValidGenerator:
    def __init__(self) -> None:
        self.calls = 0

    def generate(self, question: str, evidence: list[Evidence]) -> GeneratedAnswer:
        del question
        self.calls += 1
        if self.calls == 1:
            raise ProviderFailure("groq_http_error", 429)
        return GeneratedAnswer("supported", (evidence[0].chunk_id,))


def test_generation_retries_a_rate_limit_once_without_provider_fallback() -> None:
    """A 429 gets one deterministic bounded retry against the selected provider only."""

    waits: list[float] = []
    runner = EvaluationRunner(
        cast(Engine, object()), cast(Retriever, _RetrieverFake()), waits.append
    )
    generator = _RateLimitedThenValidGenerator()

    outcome = runner._generate_case(_case(), generator, "groq")

    assert generator.calls == 2
    assert waits == [0.25]
    assert outcome.failure_code is None
    assert outcome.citation_valid is True
