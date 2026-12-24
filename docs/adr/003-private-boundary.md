# ADR-003 — Customer-controlled private-data plane is a separate release

**Status:** Design decision only, NOT implemented, 2026-11-02

## Decision
Private repository content should remain on customer-controlled systems: ingestion, embeddings, retrieval, inference and logs. GitHub App installation and Slack identity mapping with per-user repo permissions require independent implementation/security tests.

## Warning
"Private" does not equal "never leaves organization" if responses go to Slack or the system calls hosted LLMs. Every egress must be declared and approved. V1 contains NO private source ingestion.
