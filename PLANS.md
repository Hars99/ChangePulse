# ChangePulse implementation roadmap

**Rule:** Codex implements only the phase named in the current prompt. This file is a roadmap, not blanket permission.

| Phase | Focus | Gate |
|---|---|---|
| 01 | Monorepo/bootstrap + Postgres/pgvector + typed config + health + fixtures | Local stack boots and health/tests work |
| 02 | Public GitHub/docs ingestion + sync state + idempotent update/delete | Repeated and modified fixture syncs pass |
| 03 | Dense/lexical retrieval + RRF + grounded answer/citations | Retrieval + citation/abstention tests pass |
| 04 | Slack bot transport and public answers | Mock event → queued query → cited reply |
| 05 | Evaluation harness + dashboard | Reproducible cases and comparison reports |
| 06 | Integration, fault injection, deployment docs, demo | Clean install, no secret leakage, honest results |

See `harness/build/phase-XX-*.md` for exact boundaries.

### Time and scope discipline
The 7-day MVP is a **stretch target**, not a guarantee. If blocked, ship a reliable smaller vertical slice instead of skipping tests. V2 private deployment is an independent milestone requiring a separate threat model and access-control design.

### Phase evidence
After each phase, record commands/tests and known limitations in `harness/build-log.md`; store key architectural discoveries in `harness/context/phase-XX-context.md`.

## Next roadmap — repository-scoped assistant

Phases 01–06 remain the completed V1 history. The Phase 05 retrieval audit and the Phase 06 Slack demo exposed ranking and evidence-quality limitations. The FastAPI-specific release correction addressed one query. The next work generalizes repository isolation and source preparation to FastAPI and PHP public repositories.

The initial validation repositories are `fastapi/fastapi` and `php/php-src`. Phase 07 uses the existing local operator credential for administration. Slack-based administrator login is a future option. Human review labels are `correct`, `partially correct`, `incorrect`, and `insufficient evidence`.

| Planned phase | Deliverable | Verification gate |
|---|---|---|
| 07 | Public repository registry, local admin controls and one-to-one Slack channel assignments | Disabled or unmapped repositories cannot be searched; two channels resolve independently |
| 08 | Repository-scoped continuous ingestion and default-branch commit tracking | Incremental changes, replay, deletions and independent sync state pass PostgreSQL tests |
| 09 | Source-aware processing and basic Python/PHP symbol extraction | Code, PR, issue and documentation evidence retains provenance and version references |
| 10 | Repository-scoped retrieval, evidence checks and clarification | Cross-repository queries cannot leak evidence; unsupported and stale answers abstain |
| 11 | Thread context with 24-hour expiration | Follow-ups stay within the same repository and thread; expired or revoked context is excluded |
| 12 | Local admin observability and human answer review | Dashboard shows real sync status, stage latency, failures and reviewed answers alongside automated metrics |
| 13 | End-to-end reliability and security verification | Two-repository Slack demo, prompt-injection tests, citation support and measured latency are recorded |

These are planned phases. Implement only the phase explicitly approved in the current prompt. Security and basic telemetry apply from Phase 07 onward. Private repositories, multi-organization deployment and autonomous code changes remain outside this roadmap.
