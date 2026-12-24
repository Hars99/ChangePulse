# Phase 01 — Runnable local service foundation

**State:** planned; not started. **Approval:** implement only when user gives Codex the phase prompt in `PROMPTS.md`.

## Goal
Runnable local service foundation with verifiable outputs, preserving public-source-only V1 scope.

## Required work
- Create Python project for `apps/api` with FastAPI, typed settings, health/readiness routes.
- Create local Docker Compose for Postgres+pgvector and a migration with core source/job entities.
- Establish pytest, Ruff and typecheck, DB integration fixtures, and minimal Next.js app skeleton if feasible.
- Add `.env.example` with placeholders only and documented startup commands.

**Do not:** implement GitHub, Slack, embeddings, inference or evaluation graphs yet.

**Acceptance:** health works, DB migration applies on clean startup, tests can run offline, config fails cleanly for absent required secrets only on features that need them. Report all executed commands.

## Delivery report
- List changed files and interfaces.
- List exact tests/commands and their outputs, including failures or inability to run.
- Update `harness/build-log.md` and `harness/context/phase-01-context.md`.
- Stop; request next phase rather than continuing automatically.
