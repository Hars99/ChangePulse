# Codex instructions — Slack transport

Inherits root `AGENTS.md`. Read `docs/CONTRACTS.md` and `docs/SECURITY.md`.
- Slack bot is V1 query interface for public indexed data, not an ingestion crawler for Slack history.
- Confirm Slack app/team ID, validate signed requests if using HTTP, dedup events, ack quickly and enqueue jobs.
- Never run LLM inference inside event acknowledgment; use bounded queue worker.
- Post only to the authorized request thread/DM; avoid unauthorized broadcast messages.
- No raw tokens in errors, no logs of full messages by default, no private repository claims.
- Mock Slack SDK in unit tests; do not depend on a live workspace for CI.
