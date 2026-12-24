# ADR-005 — search publication and Slack restart notice

## Context

Ingestion commits a newly observed `source_versions.is_current` version before indexing its chunks. Searching only `is_current AND indexed_at IS NOT NULL` therefore creates a temporary answer gap on an edit. Slack persists an event receipt but keeps its question only in memory, so an interrupted process cannot replay the question without storing message text.

## Decision

Current retrieval selects the latest *published* source version per source: the newest indexed version, or a confirmed deletion tombstone. A nondeleted edit becomes query-visible only when its chunk transaction sets `indexed_at`; until then the previous indexed version remains visible. A confirmed deletion immediately blocks older evidence. `is_current` continues to identify the latest ingested upstream version and may temporarily differ from the query-visible version. The query response identifies bounded coverage and the oldest recorded repository-stream sync time. That time is a freshness indicator, not proof of complete upstream coverage.

Each new version also stores its citation title. Retrieval uses that title rather than the mutable source title, so a staged rename cannot relabel an older published passage. Migration `20261224_0009` backfills retained versions from the currently stored source title; historical titles that were never stored cannot be reconstructed.

On Slack startup, persisted queued receipts receive one best-effort threaded restart notice asking the user to resend. The question remains memory-only. A successful notice marks the receipt failed; a failed post leaves it queued for a later retry. The worker rechecks active repository status before generating an answer.

## Consequences

This restores a continuous query-visible version across edit/index failures without a schema migration or whole-index rebuild. Search can temporarily return the last indexed version while a newer upstream edit is pending; the coverage note must make that uncertainty clear. A Slack post followed by a process failure before the receipt update can still cause a repeated restart notice. Exactly-once external posting requires a later delivery design. No raw Slack query is persisted.
