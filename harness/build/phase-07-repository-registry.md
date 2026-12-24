# Phase 07 — Public repository registry and Slack channel mapping

## Scope

Use `fastapi/fastapi` and `php/php-src` as the first approved public repositories. A local operator registers and disables repositories and assigns one unique Slack channel to each repository. Direct messages should direct users to a repository channel. Preserve the existing Slack event identity and duplicate checks.

## Completion gate

- Admin API rejects unauthenticated and unapproved registrations.
- PostgreSQL enforces unique repository and channel assignments.
- Disabled or unmapped channels cannot retrieve repository evidence.
- Two independent channels resolve to separate repositories in tests.
- Existing public ingestion, retrieval and Slack tests pass.

Subsequent phases add PHP ingestion, code indexing, retrieval routing, memory and admin UI. Do not claim this phase complete until the mapping is enforced in Slack and database tests pass.
