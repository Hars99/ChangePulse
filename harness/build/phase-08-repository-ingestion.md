# Phase 08 — Repository-scoped public ingestion

## Scope

Extend the existing bounded GitHub ingestion and incremental indexing worker to the approved `php/php-src` public repository while retaining `fastapi/fastapi`. Use separate sync cursor keys per repository. Track each repository's default branch and observed head commit as a versioned public source. A Slack channel is not required to collect public sources; channel registration controls Slack retrieval.

## Completion gate

- Repeated syncs create no duplicate current versions or chunks; edits supersede prior versions.
- A confirmed removal tombstones only the affected repository source. Absence from a bounded listing does not.
- A failed or partial fetch does not advance its stream cursor, and retry resumes safely.
- Default branch head changes are recorded, including a move to a commit with an older commit date.
- A completed sync indexes changed records, and repository scopes stay separate in PostgreSQL retrieval.
- Ruff, mypy, routine tests, and dedicated PostgreSQL integration tests pass.

Code parsing, symbol extraction, thread memory, and a PHP Slack channel demo remain later-phase work.
