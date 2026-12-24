# Phase 05 — Evaluation harness and dashboard

**State:** planned; not started. **Approval:** implement only when user gives Codex the phase prompt in `PROMPTS.md`.

## Goal
Evaluation harness and dashboard with verifiable outputs, preserving public-source-only V1 scope.

## Required work
- Build 30–50 case dataset workflow with human-reviewed gold sources and answerability; allow dataset growth in phases.
- Run same cases through lexical, dense, hybrid; record Recall@5, MRR, citation ID resolution, uncertainty, freshness, latency, model costs.
- Add evaluation run/version persistence and a Next.js dashboard with per-case failures, source/sync health and real measurements.
- Add tests for metric formulas and evaluation reproducibility.

**Do not:** fabricate gold labels, rely exclusively on LLM judge, present test targets as achieved metrics.

**Acceptance:** reproducible offline retrieval score computation and UI displays actual run metadata and failures.

## Delivery report
- List changed files and interfaces.
- List exact tests/commands and their outputs, including failures or inability to run.
- Update `harness/build-log.md` and `harness/context/phase-05-context.md`.
- Stop; request next phase rather than continuing automatically.
