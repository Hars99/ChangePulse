# ADR-004 — Versioned URLs for bounded public code evidence

**Status:** Accepted for Phase 09, 2026-12-23

## Decision

Store a canonical URL on each source version. Retrieval uses that version URL, falling back to the source URL for legacy fixtures. Code citations append a validated line span from the indexed chunk locator to a GitHub blob URL pinned to the observed commit.

Poll a reviewed set of five core files per approved repository through GitHub's public Contents API at one resolved default-branch SHA. A per-repository code cursor records that SHA; unchanged heads skip file requests. File and total byte limits fail the whole stream before its cursor advances. Changed source bodies receive new versions and only pending versions are reindexed. A 404 on an exact selected path is a confirmed deletion for that path. No arbitrary repository or file path is accepted.

## Why

The original `sources.canonical_url` changes when a source is edited, so historical evidence could point at the latest commit. The version URL retains the link that actually supported an indexed excerpt. Fixed paths give a reproducible first code slice without claiming whole-repository coverage or silently truncating a large tree.

## Limits

This is a bounded code sample, not full code analysis. A head change causes the selected files to be checked again; unchanged file bodies are not reindexed. Commit time is not the time each file last changed. A branch rewind can make `as_of` based on commit timestamps ambiguous, so historical branch-state claims require further coverage. The migration backfills legacy version URLs from their current source URL because earlier URL history was not stored. PHP live evidence is C runtime implementation; PHP-language parsing is verified with fixtures only. See [GitHub Contents API](https://docs.github.com/en/rest/repos/contents).
