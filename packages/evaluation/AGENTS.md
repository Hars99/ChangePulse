# Codex instructions — Evaluation

Inherits root `AGENTS.md`. Read `docs/EVALUATION.md`.
- Keep fixed, versioned, human-reviewed gold cases. Never fabricate results or adjust the gold dataset to fit output.
- Maintain comparable source snapshots, retrieval budgets, model configs and seeds where available.
- Display denominators, run ID, model, dataset version, latency environment and per-case failures.
- LLM-as-judge is supplementary; enforce deterministic citation validity and manually checked claims.
- No passing tests based on string matching a fabricated answer.
