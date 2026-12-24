# API and integration contracts (revise only with explicit review)

The health, query, and read-only reporting endpoints below are implemented. Sync remains a planned operator-only workflow, not a public mutation endpoint.

## FastAPI
- `GET /api/v1/operator/repositories` — list registered public repositories and channel assignments, operator-auth only.
- `POST /api/v1/operator/repositories` — register one approved public repository with one unique channel, operator-auth only.
- `DELETE /api/v1/operator/repositories/{owner}/{name}` — disable a registered repository, operator-auth only.
- `GET /healthz` — process alive (no sensitive data).
- `GET /readyz` — database + required services ready, without revealing credentials.
- `GET /api/v1/sources` — aggregated public-source, sync, indexing metadata; authenticated operator access.
- `POST /api/v1/sync` — manually enqueue sync for an allowlisted public source; **operator-auth only**.
- `POST /api/v1/query` — `{question, source_scope, as_of?}` → `{request_id, answer, confidence_label, citations[], knowledge_as_of, coverage_note, timings?}`. `coverage_note` describes bounded indexed coverage and the oldest recorded repository-stream sync, without claiming upstream completeness. `source_scope` is required; it must use approved public scopes, contain at most one repository, and any named repository must be active. A missing or explicitly mismatched repository scope returns 422; an unapproved, mixed-repository or disabled scope returns 403.
- `GET /api/v1/evals/runs` — persisted dataset/build summaries, authenticated operator access.
- `GET /api/v1/evals/runs/{id}` — metrics and redacted failed-case details, authenticated operator access.

Reporting endpoints use the `X-ChangePulse-Operator-Token` header and return 503 if the local operator token is not configured, or 401 for a missing/invalid token. They never return source bodies, generated answers, raw prompts, or credentials.

`Citation`: `{source_id, source_version_id, canonical_url, title, locator, source_updated_at}`. Never allow the LLM to supply an unchecked canonical URL.

## Slack transport
- `app_mention` or DM → validate Slack workspace/app identity → deduplicate `event_id` → enqueue `QueryJob` with response channel/thread → ack promptly → worker calls query service → `chat.postMessage`.
- If no source coverage or model unavailable, reply with explicit limitation rather than silence.
- If a restart loses accepted in-memory work, post a threaded resend notice from its persisted metadata receipt. Do not persist the Slack question by default.
- Respond only with public permitted knowledge in V1. No automated posting to unrelated channels.
- Use Socket Mode for developer MVP; document alternative signed HTTP events if deployed publicly.

## Public GitHub ingestion
- REST API polling, pagination/conditional requests, stable source IDs, source-provided URLs and update times.
- Normalized event `{source_key, upstream_version, content_hash, action: upsert|delete, observed_at, trace_id}`; event idempotency key required.
- Optional owner-configured webhook: verify HMAC of raw payload and dedupe delivery ID before queueing.

## Failure response codes
Validation (400/422), no allowed sources (403), source not found (404), rate-limit (429), upstream unavailable (503), queued async work (202). Expose safe error codes, not stack traces, API keys or raw source content.
