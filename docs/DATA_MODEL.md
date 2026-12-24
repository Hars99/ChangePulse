# Proposed schema (implementation design, not existing tables)

## Design constraints
Use UUID primary keys for internal records and stable natural keys for external sources. All times timezone-aware UTC. Public-only visibility is mandatory in V1; model fields should allow **future** authorization without pretending ACLs are implemented.

| Table | Important fields and constraints |
|---|---|
| `sources` | `id`, `source_type`, `owner`, `collection`, `upstream_id`, `canonical_url`, `title`, `visibility='public'`, unique `(source_type,owner,collection,upstream_id)` |
| `source_versions` | `id`, `source_id`, `upstream_version`, `content_hash`, versioned `title` and `canonical_url`, `source_updated_at`, `observed_at`, `indexed_at`, `is_current`, `is_deleted`; unique `(source_id, upstream_version, content_hash)` |
| `chunks` | `id`, `source_version_id`, `ordinal`, `text`, `embedding vector(d)`, `tsv`, `token_count`, `citation_locator`, unique `(source_version_id,ordinal)`; indexed by version and FTS/vector |
| `ingestion_jobs` | `id`, `source_key`, `event_key`, `status`, `attempts`, `locked_until`, `next_attempt_at`, `error_code`; unique `event_key` where known |
| `sync_cursors` | `source_group`, `cursor_json`, `last_attempt_at`, `last_success_at`, `status`, `last_error` |
| `query_runs` | `id`, `request_id`, `source_scope`, `started_at`, `duration_ms`, `token_counts`, `estimated_cost`, `outcome`; **no raw text by default** |
| `answer_citations` | `query_run_id`, `source_version_id`, `chunk_id`, `canonical_url`, `locator` |
| `eval_cases` | `id`, `dataset_version`, `question`, `gold_source_ids`, `expected_facts`, `category`, `as_of`, `reviewer_status` |
| `eval_runs` | `id`, `dataset_version`, `git_commit`, `model_id`, `embedding_id`, `started_at`, `completed_at`, `config_json` |
| `eval_case_results` | `eval_run_id`, `case_id`, `retrieved_source_ids`, `recall_at_5`, `citation_valid`, `human_label`, `latency_ms`, `error_type` |

## Source/version semantics
- `source_versions` contains successive snapshots; `is_current` identifies the newest ingested upstream version. During indexing, query-visible current evidence can remain on the last indexed older version until the replacement's `indexed_at` commits. A confirmed deletion tombstone blocks older evidence immediately (ADR-005).
- A delete is a tombstone/version event and marks active evidence unavailable for default retrieval.
- `source_updated_at` = upstream timestamp; `observed_at` = discovery time; `indexed_at` = after DB transaction has made data searchable.
- A GitHub PR/issue is a **documentary record**, not a guarantee that a code change is currently present in production.
- Set `d` from the chosen embedding model; migration requires explicit versioned reindexing, not mixing dimensions.

## Suggested API DTOs
Read `docs/CONTRACTS.md`; do not expose `chunks.text` to metrics/log APIs by accident.
