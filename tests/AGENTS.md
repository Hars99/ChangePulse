# Codex instructions — Tests

Inherits root `AGENTS.md`. Read `docs/SECURITY.md` and `docs/EVALUATION.md`.
- Prefer stable fixtures and mocking to live vendor API calls. CI must not require real Gemini/Slack/GitHub tokens.
- Test negative/security cases as seriously as the happy path: private-source rejection, prompt injection, invalid signatures, stale index, source deletion, missing evidence, rate limits, dedup/retry.
- Report failing assertions directly. Never skip or weaken a test to satisfy phase completion.
