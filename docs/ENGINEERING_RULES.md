# Engineering and code review rules

## General
- Prefer boring, maintainable patterns over advanced frameworks added for appearance.
- API models: explicit Pydantic request/response types and documented error codes.
- Python: 3.12, type hints, Ruff, pytest, SQLAlchemy 2 + Alembic. No blocking I/O in async handlers.
- TypeScript: strict TS, ESLint, small accessible components; no secrets in client bundles.
- Use UTC timestamps in persistence and return timezone-aware ISO8601 values.
- Keep network SDKs behind adapters so tests can use deterministic fakes.
- External request timeouts, bounded concurrency, retries with jitter and max attempts required.
- Use correlation IDs and structured metadata-only logs; avoid logging source text/prompts/responses by default.
- Do not store an entire source payload in an event log when stable IDs and a content hash suffice.

## Data consistency
- Unique source key = (`source_type`, `owner`, `repo_or_collection`, `upstream_id`).
- Event key = upstream event ID if available or stable id/version hash; replay must be harmless.
- A change replaces the query-visible chunk set when the new version's indexing transaction commits; a confirmed deletion excludes the old set immediately. `is_current` tracks the last ingested version and may lead the query-visible version during indexing (ADR-005).
- Maintain source timestamps and `indexed_at`, do not confuse `updated_at` with ingestion timestamp.

## Retrieval and LLM
- No dynamic Python/SQL evaluation from user or source content.
- Use parameterized SQL and safe query builders; never let LLM generate arbitrary executable database queries.
- Canonical source IDs and citations are backend-validated. If not verifiable, omit assertion.
- Model/provider failure returns a meaningful error; never fabricate an answer as fallback.
- No arbitrary web browsing or shell tools controlled by the LLM in V1.
- Avoid storing Slack message history as the knowledge base.

## Testing and reviews
- Unit tests for parser/ranking and changes; integration tests for DB, reindexing, Slack event handling; E2E mocked public input.
- Test negative cases: outdated sources, deletions, duplicates, irrelevant retrieval, unanswerable queries, malicious injected GitHub text.
- Document test sample sizes and system configuration for all numbers.
- CI must fail on lint, type errors, failing test suite and accidental secret scan findings if configured.
- Never reduce test assertions to force a green build.
