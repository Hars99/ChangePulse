# Phase 02 context — 2026-11-16

## Decisions
- Phase 02 has a deliberately fixed allowlist: the public `fastapi/fastapi` repository and FastAPI’s public release-notes page. Environment configuration can tune bounded polling but cannot broaden either source.
- GitHub issues and pull requests use separate source types. Pull request entries from GitHub’s shared issues endpoint are filtered before normalization to avoid duplicates.
- Source bodies are stored as permitted public content in `source_versions`; worker logs and CLI output contain only identifiers, counts, and safe error codes.
- Stream cursors keep only ETag metadata. A stream transaction commits normalized records and its cursor together; failed streams preserve the previous cursor. A listing omission never deletes a record. Only an explicit confirmed deletion event (the exact docs URL returning 404, or a future confirmed upstream event) can tombstone a version.
- The initial content hash is content/action based, not timestamp based. This keeps source records idempotent when an upstream source does not offer a stable update timestamp or ETag.
- `indexed_at` remains `NULL`. Phase 03 owns chunking, embedding, and making versions searchable.

## Observed evidence
- Python validation used `Python 3.12.10` through `uv`.
- Deterministic adapter tests and explicit PostgreSQL integration tests passed. The integration database is protected by its required `changepulse_test` name.
- A live public sync completed four bounded streams. The final replay did not create a version and GitHub conditional requests avoided unchanged work.

## Remaining risks
- The bounded first-page live GitHub issue listing contained only pull request entries, so no live `github_issue` row was observed; fixtures verify issue/PR separation without relying on vendor ordering.
- The official docs response did not provide stable update metadata during the initial live test. Content-hash idempotency handles this safely, but an exact historical upstream modification time is unavailable for that source response.
- The existing Starlette test-client dependency warning remains outside Phase 02 scope.
