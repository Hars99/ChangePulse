# Prompts for Codex (copy one at a time)

## Start with Phase 1 — BUILD, not more planning

```text
You are implementing Phase 01 of ChangePulse.
Read AGENTS.md, GOALS.md, PLANS.md, docs/PRD.md, docs/ARCHITECTURE.md, docs/SECURITY.md, docs/ENGINEERING_RULES.md, and harness/build/phase-01-foundation.md.
Inspect the existing repository first. Then implement ONLY Phase 01: runnable API bootstrap, local database/pgvector, migration, typed settings, health route, fixture test setup, and minimal web scaffold if listed in the phase file.
Do not implement RAG, Slack, GitHub ingestion, or private repositories yet.
Before editing, briefly outline files and checks. Build, run available tests, report exact commands/results, update harness/build-log.md and a phase context note, and stop. Do not claim unrun tests passed.
```

## Subsequent phases

```text
Read the root and directory-scoped AGENTS.md files plus GOALS.md, PLANS.md and the current relevant docs. Implement ONLY harness/build/phase-02-ingestion.md. Use deterministic fixtures for duplicate events, edits, deletions, pagination and rate limits. Run tests and stop after reporting evidence.
```

```text
Read all applicable instructions. Implement ONLY harness/build/phase-03-rag.md, including lexical/dense retrieval, RRF, provenance, citations, abstention and tests. Do not create a multi-agent swarm or invent evaluation scores.
```

```text
Read all applicable instructions. Implement ONLY harness/build/phase-04-slack.md, covering public-scope bot authentication, fast event acknowledgement, deduplication and queued processing. Verify with mocked events before using real workspace credentials.
```

```text
Read all applicable instructions. Implement ONLY harness/build/phase-05-evaluation-ui.md, including the labeled dataset format, metrics, benchmarks and simple monitoring UI. Show failures, not just a single score.
```

```text
Read all applicable instructions. Implement ONLY harness/build/phase-06-release.md. Run integration/security checks, document exact limitations, and prepare a reproducible demonstration without deploying or pushing unless asked.
```

## Review prompt (between phases)

```text
Review changes from the most recent phase against AGENTS.md, GOALS.md, docs/SECURITY.md, docs/CONTRACTS.md, and the applicable phase acceptance criteria. Perform a read-only code review. Prioritize correctness, secrets, prompt injection, source attribution, index consistency, error handling, tests, and unnecessary complexity. Report actionable findings with file paths and severity. Do not edit unless I explicitly ask.
```
