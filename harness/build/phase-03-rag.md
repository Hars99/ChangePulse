# Phase 03 — Search and grounded answers

**State:** planned; not started. **Approval:** implement only when user gives Codex the phase prompt in `PROMPTS.md`.

## Goal
Search and grounded answers with verifiable outputs, preserving public-source-only V1 scope.

## Required work
- Index changed docs using locally generated embeddings, pgvector and Postgres FTS.
- Implement lexical, dense and RRF retrieval with consistent metadata/time filters.
- Add provider abstraction and one Gemini public-data generation adapter; validate source/citation IDs and abstention.
- Deliver FastAPI query contract and tests for current/history and unsupported answers.

**Do not:** build multi-agent tool orchestration, proprietary-code ingestion or auto code edits.

**Acceptance:** fixed sample queries return valid citations, deterministic retrieval tests pass, hallucinated source IDs rejected.

## Delivery report
- List changed files and interfaces.
- List exact tests/commands and their outputs, including failures or inability to run.
- Update `harness/build-log.md` and `harness/context/phase-03-context.md`.
- Stop; request next phase rather than continuing automatically.
