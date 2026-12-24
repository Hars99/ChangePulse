# ADR-002 — PostgreSQL/pgvector and lean workers

**Status:** Accepted for V1, 2026-11-02

## Decision
Use PostgreSQL + pgvector + PostgreSQL FTS for storage/retrieval. Python FastAPI + SQLAlchemy/Alembic for backend, Python worker with Postgres lease/retry job table. Next.js for read-only dashboard, Slack Bolt for chat, Gemini for **public** text generation, local sentence embeddings.

## Why
Reduces infrastructure and service-to-service complexity while enabling dense/lexical retrieval, metadata filters and source versions in one transactional data store.

## Constraints
No new queue/vector service without benchmark or operational need. Interface boundaries allow switching retrieval or model providers. Always compare simple baseline against hybrid.
