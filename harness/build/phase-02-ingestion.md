# Phase 02 — Public change ingestion

**State:** planned; not started. **Approval:** implement only when user gives Codex the phase prompt in `PROMPTS.md`.

## Goal
Public change ingestion with verifiable outputs, preserving public-source-only V1 scope.

## Required work
- Implement allowlisted public GitHub releases/PR/issues adapter and a narrowly scoped official documentation adapter.
- Implement normalization, sync cursor, ETag/conditional fetch if supported, paginated polling, event records and retry policy.
- Hash and version documents; stage/activate updates and exclude deleted documents from current retrieval.
- Create deterministic mock fixtures (add, edit, delete, replay, out-of-order, rate-limited API).

**Do not:** ingest private repos, require live network for CI, or generate an LLM answer.

**Acceptance:** repeat sync is idempotent, old content is not current after update, deleted content is absent, failure recovery tested.

## Delivery report
- List changed files and interfaces.
- List exact tests/commands and their outputs, including failures or inability to run.
- Update `harness/build-log.md` and `harness/context/phase-02-context.md`.
- Stop; request next phase rather than continuing automatically.
