# ADR-001 — Keep V1 public, focused and measurable

**Status:** Accepted for V1, 2026-11-02

## Decision
The MVP supports permitted public GitHub project records/docs/releases, Slack Q&A, incremental indexing and evaluation. Private repositories, Slack history ingestion, full code analysis, automatic remediation and security scanning are postponed.

## Why
The portfolio goal requires a testable end-to-end pipeline quickly. Broad product scope would delay security reviews, benchmarking and deployment.

## Trade-offs
Demonstration initially uses public data and does not prove enterprise privacy. We will design clean source boundaries so a customer-run private data plane can be developed and tested later.
