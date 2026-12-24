# Phase 01 context — 2026-11-16

## Decisions
- The local database is PostgreSQL 16 with the maintained `pgvector/pgvector:pg16` image. The initial migration enables the `vector` extension but does not add chunk embeddings; embedding/index behavior belongs to Phase 03.
- Phase 01 persists only foundational source/version and job/cursor metadata. It has no public-source adapter, Slack transport, retrieval, generation, or evaluation behavior.
- Configuration is read from `CHANGE_PULSE_` environment variables and the repository-root `.env`. Local defaults are deliberately non-secret; later feature-specific credentials are absent and not required for foundation startup.
- `/healthz` checks process liveness only. `/readyz` uses `SELECT 1` through SQLAlchemy and returns a sanitized 503 response when the database is unavailable.
- Database integration tests require `CHANGE_PULSE_TEST_DATABASE_URL` and reject URLs that do not name `changepulse_test`, preventing accidental execution against the development database.

## Observed local evidence
- Docker Compose PostgreSQL became healthy, the initial migration applied, and `vector` plus the four initial tables were present.
- API formatter, lint, type checks, unit tests, migration integration test, web lint, and production build all completed successfully. See `harness/build-log.md` for exact commands and warnings.

## Remaining risks
- The FastAPI/Starlette test client currently reports a compatibility deprecation warning. It does not affect the executed health contract tests but should be revisited when updating dependencies.
- npm audit reported 7 moderate dependency-tree vulnerabilities. No `npm audit fix` was run because upgrades require review and testing.
