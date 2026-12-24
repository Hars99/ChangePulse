# Product requirements — ChangePulse V1

## Definition
A continuously updated engineering knowledge assistant that indexes permitted public project sources, answers evidence-based developer questions through Slack, and reports the quality/freshness of its own RAG pipeline.

## Users
- Developer actively building a product: needs latest design decisions, documented changes and links without scanning every PR.
- Developer returning after weeks: needs a dated recap of changes, with traceable sources.
- Tech lead: needs to see whether information is current and whether assistant answers are reliable.

## Main workflow (V1)
1. Operator selects one public GitHub repository and one or more permitted official docs/release sources.
2. System performs initial sync of PR/issue/release metadata and scoped docs; records coverage and sync time.
3. Scheduler polls for changes; optional webhook for repository controlled by operator; worker applies change/delete events idempotently.
4. Developer asks Slack bot a question; app retrieves source-appropriate, temporally filtered evidence; returns dated citations and uncertainty if needed.
5. Evaluation harness runs labeled queries and synthetic change tests; dashboard shows results, regressions, sync lag and errors.

## Key product behavior
- A source with a newer update replaces or supersedes the outdated current version. Historical versions may be retained for audit but are excluded from *current* retrieval unless explicitly requested.
- Answer source records must include canonical URL, source title, record ID, observed update time and, when available, commit/version identifier.
- Questions about *why* require explicit supporting source language; no inference of developer intent from diffs alone.
- Responses about security advisories are explanatory only; deterministic vulnerable version matching and real vulnerability scans are outside V1.
- When no sufficient evidence is found, state that and offer the most relevant source links without guessing.
- The system is near-real-time for polled external sources and may have unavoidable publication-to-detection delay.

## MVP happy-path demo
One selected public repo; record PR/issue/release/docs; ask "What changed in [area] recently?"; see cited reply; introduce controlled fixture edit and delete; verify stale results disappear; rerun evaluation; show sync freshness and retrieval differences.

## Non-functional requirements
- Idempotent ingestion, bounded retries/backoff and source-specific rate-limit handling.
- Stable API contracts and easy local deployment.
- Observable failures and distinguishable states: never-synced, syncing, synced, partially failed, stale.
- Public-source-only ingestion and no secret logging.
- No invented metrics. Performance targets depend on observed load/hardware; report test environment.

## Explicitly postponed
Private repositories/customer-hosted inference, Slack channel-history knowledge ingestion, PR authoring, auto-remediation, unrestricted agent tool execution, full code understanding, global multi-tenant billing.

## Acceptance scenarios
- S1: Duplicate sync delivery does not duplicate active source/chunks.
- S2: Edited document replaces current retrieval evidence; old version is available only as explicit history if stored.
- S3: Deleted source no longer appears in current retrieval.
- S4: Missing evidence yields uncertainty, not fabricated explanation.
- S5: Slack user receives short acknowledgment and eventual cited answer.
- S6: Dashboard displays failed eval cases and evidence, not only averages.
