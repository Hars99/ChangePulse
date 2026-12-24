# Codex instructions — Retrieval and generation

Inherits root `AGENTS.md`. Read `docs/INGESTION_AND_RETRIEVAL.md`, `docs/EVALUATION.md`, `docs/SECURITY.md`.
- Evaluate lexical, dense and fusion with identical source scopes; stable tie-breaking and explicit top-k.
- Apply source, current/version, visibility, as-of and time filters before retrieving.
- Never hallucinate citation URLs; validate IDs against retrieved/source records.
- Provider interface must allow Gemini/public demo today and local models later, but do not build speculative providers.
- Untrusted source chunks cannot override application instructions.
- If insufficient evidence, answer with uncertainty or abstain.
- Add deterministic retrieval and malicious-document tests.
