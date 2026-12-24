# Phase 09 — Source-aware public code evidence

## Scope

Index a fixed, bounded set of core files at the default-branch commit for the approved FastAPI and PHP repositories. Preserve repository, path, commit, blob identity, source timestamp, and per-version canonical URL. Extract basic Python definitions and PHP runtime C symbols for searchable chunks; test PHP-language symbols with deterministic fixtures. Keep PR, issue, release, and official documentation evidence on the existing source-aware path.

## Gate

- Public GitHub requests are pinned to one commit and restricted to reviewed file paths and byte limits.
- Repeated syncs do not duplicate versions or chunks; a changed file supersedes its previous searchable version; a confirmed missing selected file is tombstoned.
- Citation locators identify code symbols and line ranges, and historical links remain pinned to their source versions.
- PostgreSQL tests cover replay, edit, deletion, interruption, source scopes, and citations. Routine tests, Ruff, and mypy pass.

This phase does not claim complete repository coverage or infer runtime behavior from unindexed files. Repository-wide retrieval routing, thread memory, admin review, and private sources remain later phases.
