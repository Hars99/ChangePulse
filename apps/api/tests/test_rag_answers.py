"""Deterministic grounded-answer validation tests."""

from datetime import UTC, datetime

import pytest

from packages.rag.core import AnswerService, Evidence, GeneratedAnswer, ProviderFailure


class FakeRetriever:
    def __init__(self, evidence: list[Evidence]) -> None:
        self.evidence = evidence
        self.calls = 0

    def search(
        self,
        question: str,
        mode: str,
        top_k: int,
        as_of: datetime | None,
        source_scopes: tuple[str, ...] | None = None,
    ) -> list[Evidence]:
        del question, mode, top_k, as_of, source_scopes
        self.calls += 1
        return self.evidence


class FakeGenerator:
    def __init__(self, result: GeneratedAnswer | Exception) -> None:
        self.result = result
        self.calls = 0

    def generate(self, question: str, evidence: list[Evidence]) -> GeneratedAnswer:
        del question, evidence
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def evidence() -> Evidence:
    return Evidence(
        "chunk-1",
        "source-1",
        "version-1",
        "Public",
        "https://example.test",
        "chunk:0",
        datetime.now(UTC),
        "release public evidence",
        1.0,
    )


def test_valid_citation_is_returned() -> None:
    answer, citations, abstained = AnswerService(
        FakeRetriever([evidence()]), FakeGenerator(GeneratedAnswer("supported", ("chunk-1",)))
    ).answer("release", "hybrid", 5, None)
    assert answer == "supported" and len(citations) == 1 and not abstained


def test_invented_citation_and_provider_failure_are_rejected() -> None:
    with pytest.raises(ProviderFailure):
        AnswerService(
            FakeRetriever([evidence()]), FakeGenerator(GeneratedAnswer("bad", ("invented",)))
        ).answer("release", "hybrid", 5, None)
    with pytest.raises(ProviderFailure):
        AnswerService(FakeRetriever([evidence()]), FakeGenerator(ProviderFailure("down"))).answer(
            "release", "hybrid", 5, None
        )


def test_empty_evidence_abstains() -> None:
    answer, citations, abstained = AnswerService(
        FakeRetriever([]), FakeGenerator(GeneratedAnswer("unused", ()))
    ).answer("missing", "hybrid", 5, None)
    assert abstained and not citations and "Insufficient" in answer


@pytest.mark.parametrize(
    "question, expected_phrase",
    [
        ("what is this PHP ?", "authoritative overview source"),
        ("What is PHP?", "authoritative overview source"),
        ("explain more about it ?", "Which release"),
        ("Tell me more about that", "Which release"),
    ],
)
def test_ambiguous_php_questions_clarify_without_retrieval_or_generation(
    question: str, expected_phrase: str
) -> None:
    retriever = FakeRetriever([evidence()])
    generator = FakeGenerator(GeneratedAnswer("unsupported", ("chunk-1",)))
    answer, citations, abstained = AnswerService(retriever, generator).answer(
        question, "hybrid", 5, None, ("php/php-src",)
    )
    assert abstained and not citations and expected_phrase in answer
    assert retriever.calls == 0 and generator.calls == 0


def test_specific_php_release_question_still_reaches_generation() -> None:
    retriever = FakeRetriever([evidence()])
    generator = FakeGenerator(GeneratedAnswer("supported", ("chunk-1",)))
    answer, citations, abstained = AnswerService(retriever, generator).answer(
        "What changed in PHP 8.6.1?", "hybrid", 5, None, ("php/php-src",)
    )
    assert answer == "supported" and len(citations) == 1 and not abstained
    assert retriever.calls == 1 and generator.calls == 1
