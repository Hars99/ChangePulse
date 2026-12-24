"""CLI for reproducible retrieval evaluation and explicit optional generation checks."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import cast

from app.config import Settings
from app.db import get_engine
from packages.evaluation.engine import DEFAULT_DATASET_PATH, EvaluationRunner, GenerationProvider
from packages.rag.core import Generator, Retriever, trained_embedder
from packages.rag.providers import EvidenceEchoProvider, select_provider


def main() -> int:
    """Run one persisted evaluation and emit a machine-readable report without raw source text."""

    parser = argparse.ArgumentParser(
        description="Evaluate ChangePulse retrieval and grounded answers"
    )
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET_PATH)
    parser.add_argument("--generation-provider", choices=("none", "echo", "groq"), default="none")
    parser.add_argument("--generation-concurrency", type=int, default=1)
    parser.add_argument("--output", type=Path, help="write the sanitized JSON report to this path")
    arguments = parser.parse_args()
    settings = Settings()
    provider = cast(GenerationProvider, arguments.generation_provider)
    generator: Generator | None = None
    if provider == "echo":
        generator = EvidenceEchoProvider()
    elif provider == "groq":
        generator = select_provider(
            "groq",
            settings.gemini_api_key,
            settings.gemini_model,
            settings.groq_api_key,
            settings.groq_model,
        )
    retriever = Retriever(get_engine(), trained_embedder().embed)
    report = EvaluationRunner(get_engine(), retriever).run(
        arguments.dataset,
        provider,
        generator,
        arguments.generation_concurrency,
    )
    payload = report.to_json()
    if arguments.output:
        arguments.output.write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
