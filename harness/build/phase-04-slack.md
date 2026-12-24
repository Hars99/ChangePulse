# Phase 04 — Slack public-data assistant

**State:** planned; not started. **Approval:** implement only when user gives Codex the phase prompt in `PROMPTS.md`.

## Goal
Slack public-data assistant with verifiable outputs, preserving public-source-only V1 scope.

## Required work
- Implement Slack Bolt bot for a single workspace in development, using Socket Mode.
- Handle mention/DM, app/team checks, dedupe, prompt/event sanitization, queue job, quick acknowledgment and async answer post.
- Respect thread context, handle unavailable model/index gracefully, preserve validated citations.
- Use mocks for tests; document credentials setup without storing tokens.

**Do not:** ingest Slack history, support private repositories or claim multitenancy.

**Acceptance:** mock Slack event enters queue and leads to cited public-data reply; duplicated event not double-posted; secrets absent from logs.

## Delivery report
- List changed files and interfaces.
- List exact tests/commands and their outputs, including failures or inability to run.
- Update `harness/build-log.md` and `harness/context/phase-04-context.md`.
- Stop; request next phase rather than continuing automatically.
