# System architecture (approved V1 design)

## Principles
One Python backend + Python workers, one Next.js UI, one PostgreSQL/pgvector database, minimal moving parts. Keep transport, ingestion, retrieval and evaluation separate. Add agentic loops only after a baseline demonstrates need.

## Context / data flow

```mermaid
flowchart TD
  GH[Public GitHub API: PRs / issues / releases] --> IW[Ingestion worker]
  DOC[Permitted public documentation] --> IW
  IW --> EVENT[Idempotent normalized records and sync cursors]
  EVENT --> DB[(PostgreSQL: records, metadata, audit)]
  EVENT --> IDX[(pgvector + text search)]
  SL[Slack Bot: mentions or DM] --> Q[Query API / job queue]
  WEB[Next.js dashboard] --> API[FastAPI]
  Q --> API
  API --> RET[Hybrid retrieval and source filters]
  RET --> IDX
  RET --> LLM[Public-data-only Gemini provider]
  LLM --> API
  API --> SL
  API --> DB
  EVAL[Evaluation runner] --> RET
  EVAL --> DB
  WEB --> EVAL
```

## Deployable units
- **api:** FastAPI, typed API contracts, query orchestration, source validation, status/evaluation endpoints.
- **ingestion worker:** one public GitHub/docs adapter per source, stable source IDs, queues, dedup, retries, embedders.
- **slack bot:** Slack Bolt, receives events, verifies transport/install identity, acknowledges and enqueues requests, posts public-source-only response.
- **rag package:** query parsing, deterministic time filters, lexical + vector search, rank fusion, provider adapter, citations, abstention.
- **evaluation package:** fixed datasets, deterministic retrieval metrics, optional LLM grader clearly marked as probabilistic, latency/freshness costs.
- **web:** Next.js developer-facing read-only dashboard; do not duplicate retrieval business logic in TypeScript.
- **database:** PostgreSQL with `pgvector` extension for embeddings and native full text search for lexical retrieval.

## Queue choice for V1
Use a Postgres-backed jobs table and a bounded worker loop with lease/claim semantics and retries to avoid introducing another broker. Add Redis/RQ only if actual throughput warrants it. Enqueue before Slack event acknowledgment; do heavy work outside request handler. Pollers and webhook handlers create the same normalized job/events.

## Data freshness model
- GitHub source `updated_at` is **source update time**.
- `observed_at` is when we noticed the update.
- `indexed_at` is when it became retrievable.
- Latency from update to index includes upstream polling delay; report separately when possible.
- Current retrieval selects the latest indexed version per source, unless a newer confirmed deletion tombstone exists, plus source visibility/time filters. During indexing, this can be older than the latest ingested `is_current` version.
- When a source edit changes its chunks, the indexing transaction publishes the new query-visible set atomically; do not leave a mixed old/new retrieval window. See ADR-005.

## Retrieval and answer flow
1. Parse requested project, timeframe and evidence type.
2. Apply **structural filters first** (public-only, source, repository, current-vs-history, date).
3. Dense retrieval and PostgreSQL FTS in parallel; fuse with RRF, optionally rerank only if evaluated.
4. Check evidence availability, construct a bounded context including canonical source links, mark all content untrusted.
5. Generate structured claims and citations via provider adapter. Validate each cited source ID exists in retrieved set.
6. Abstain on unsupported asks; record latency and metadata-only traces by default.

## Versioning and scope
Repo/PR/issue history is supporting knowledge; full static analysis is NOT a V1 feature. Favor precise source links over speculative change summaries. Public URLs and non-secret metadata are stored; copyrighted source content is used only when permitted.

## Next architecture — public multi-repository assistant

Phases 01–06 remain the V1 foundation described above. They delivered public ingestion, versioned indexing, hybrid retrieval, cited answers, Slack transport, evaluation and a local read-only dashboard.

### Why extend it

The Phase 05 audit found lexical matching missed indexed evidence. The Slack FastAPI 0.160.0 demo retrieved a general release-notes passage instead of the specific release. A narrow release lookup improved that example but does not generalize across projects. A live Slack job took 37,312 ms and fresh model initialization measured roughly 12–15 seconds. These observations motivate better source preparation, repository boundaries and stage timing.

### Planned operating model

- A local administrator registers approved public repositories and assigns exactly one Slack channel to each repository. Each channel resolves to one repository. Cross-repository requests receive a redirect where an authorized channel is known. Unmapped channels ask for clarification.
- Share application code and PostgreSQL tables, with stable repository IDs and independent sync state. Enforce active repository scope before retrieval and memory lookup. Channel mapping alone does not establish authorization.
- Track the default branch and indexed commit as the current code snapshot. Incrementally process changed files and preserve historical versions. Link PRs, issues, releases and commits where upstream metadata supports the relationship.
- Prepare evidence by source type. Preserve code symbols and paths through language-aware parsing, meaningful documentation sections, PR descriptions and changed files, and issue status. Remove navigation. Current behavior comes from indexed code at the recorded commit. Historical reasons require explicit supporting evidence.
- Resolve repository and explicit entities, then use exact metadata lookup and scoped lexical/dense search. Check evidence relevance, version and coverage before generation. Validate citations and abstain when support is insufficient. Add planning complexity only when evaluations show a need.
- Keep thread context for up to 24 hours, including repository, referenced entities and evidence IDs. Recheck access and freshness on each follow-up. Memory cannot grant access or establish current facts.
- Trace ingestion and requests with metadata-only correlation IDs, timings and safe failure categories. The local admin dashboard should show sync health, freshness, failures, traces and evaluation results. Human reviews supplement automated retrieval, citation, isolation and latency checks. Optional LLM judging requires calibration against human labels.

### Boundaries and failure handling

The first validation uses `fastapi/fastapi` and `php/php-src`. A single local operator credential protects administration initially. Slack-based administrator login is a future option. Human reviews classify answers as correct, partially correct, incorrect, or insufficient evidence. Unsupported questions, cross-repository requests and suspicious instructions receive safe responses while unrelated requests continue.

Public, permitted sources remain the only approved data. Private repositories require a separate security design and approval. Slack events and source text are untrusted. Enforce access and citation rules in the backend, keep credentials server-side, and avoid logging raw prompts or source bodies. Disable retrieval immediately when a repository is removed. Handle invalid requests individually and retry transient failures within bounds. Hosted generation sends selected public evidence to the configured provider.

This section records the agreed design direction. The existing implementation remains V1 until the planned work is implemented and verified.

Phase 09 now implements a bounded code-evidence slice for five reviewed files in each of `fastapi/fastapi` and `php/php-src`. It stores a canonical URL per source version and indexes basic Python and PHP runtime C symbols with line citations. The PHP-language parser is fixture-tested. This does not establish full repository coverage, repository-wide code reasoning, or current behavior outside the selected files; later retrieval and evaluation work must enforce those limits. See `docs/adr/004-versioned-code-citations.md`.

Phase 10 resolves one explicitly named indexed code symbol by its stored symbol locator, and named FastAPI/PHP releases by their exact records, before broad lexical/dense ranking. The exact lookup applies the same public, repository, version, deletion and indexed filters; an absent named entity leaves no evidence for generation. The direct query API requires explicit scopes, permits at most one repository and checks that repository's active registry state. This improves evidence selection for named entities but does not establish factual support for arbitrary generated claims or complete code coverage.

The Phase 10 reliability pass makes query-visible publication depend on the indexing transaction rather than the ingestion commit, and reports bounded coverage plus the oldest recorded stream sync in answers. Slack restart recovery sends a resend notice from metadata-only receipts and rechecks repository status before generation. See ADR-005. Human-supported two-repository evaluation and a live PHP channel demonstration remain pending.

## Scaling / V2 extension
V2 private repos require customer-hosted ingestion/index/inference, a GitHub App with least privilege, identity mapping and query-time ACL filters **before retrieval**. A hosted Gemini call or Slack response is a separate egress path that must be documented and authorized. See `docs/SECURITY.md`.
