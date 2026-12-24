# Codex instructions — FastAPI application

Inherits root `AGENTS.md`. Read `docs/CONTRACTS.md`, `docs/DATA_MODEL.md`, `docs/SECURITY.md`.
- All HTTP input/output typed with Pydantic; sanitize errors and enforce operator authentication for mutating/status endpoints.
- No GitHub API, Slack SDK or Gemini SDK in route handlers: call domain services/adapters.
- Model source/citation IDs as backend-controlled, not LLM-controlled fields.
- No raw prompt/source content in request logs; redact secrets.
- Do not accept arbitrary source URLs for ingestion; use configured allowlist of public sources.
- Unit tests for validation and auth; integration tests for persistence and API contracts.
