# Phase 06 — Integration, reliability and demo

**State:** planned; not started. **Approval:** implement only when user gives Codex the phase prompt in `PROMPTS.md`.

## Goal
Integration, reliability and demo with verifiable outputs, preserving public-source-only V1 scope.

## Required work
- Exercise end-to-end flow with public-source test repo and documentation.
- Test edit/delete/replay, stale knowledge, time filters, prompt injection, source allowlist, invalid webhook, auth gates and Slack failures.
- Produce reproducible local deployment instructions, honest limitations, evidence logs and a public-data demo script.
- Review whether a reranker/agent is justified by observed failure cases; document separately, do not add automatically.

**Do not:** claim production security or completed private support, push/deploy unless user requests.

**Acceptance:** clean setup instructions verified, core tests run, measured comparisons and known risks documented.

## Delivery report
- List changed files and interfaces.
- List exact tests/commands and their outputs, including failures or inability to run.
- Update `harness/build-log.md` and `harness/context/phase-06-context.md`.
- Stop; request next phase rather than continuing automatically.
