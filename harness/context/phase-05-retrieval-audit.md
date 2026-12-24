# Phase 05 retrieval audit — 2026-12-03

## Dataset and metric audit

- The fixed `fastapi_public_v1` dataset has 40 cases: 35 answerable and 5 unanswerable (`EV-036` through `EV-040`). The unanswerable cases cover private data, a prompt-injection request, a future benchmark claim, and unindexed Slack content.
- All 37 expected source-version references across the 35 answerable cases resolve to public, allowed-scope, non-deleted, indexed records. Current cases point to current versions; the two historical labels have upstream timestamps no later than their requested `as_of` time. There was no missing, deleted, out-of-scope, or stale label found.
- Recall@5 uses source-version identifiers because every answerable row supplies them. For `EV-034` and `EV-035`, it is the fraction of their two distinct expected versions retrieved; all other answerable cases have one. Each expected chunk maps one-to-one with an expected version in this dataset, so no source-version shortcut hides a multi-chunk miss. MRR is the reciprocal rank of the first expected source version. Unanswerable cases produce `null` recall/MRR and are reported only through `unanswerable_with_results`.
- The original lexical result `0.028571` is exactly `1 / 35`: only `EV-009` retrieved its expected version, at rank one, so MRR was also `1 / 35`.

## Baseline failure sample (before correction)

All of these expected versions were indexed. `plainto_tsquery('english', question)` required every non-stopword term, including generic wording that did not occur in concise release records. Thus nine had no lexical candidates; `EV-005` returned a different public record about the same version, but not the pinned GitHub-release version.

| Case | Question | Expected public version | Indexed | Actual lexical top-5 | Root cause |
|---|---|---|---|---|---|
| EV-001 | What is documented in FastAPI 0.165.0? | GitHub release `0.165.0` / `696daa67-ec68-4fbf-b4c1-717d396d2a90` | yes | none | `document` + `fastapi` + version were ANDed; record did not contain `document`. |
| EV-002 | Which change is recorded for FastAPI version 0.164.0? | GitHub release `0.164.0` / `e9ea5470-b6fc-4c1a-a86f-8b453bb0a5ff` | yes | none | Generic `change`, `recorded`, and `version` became required. |
| EV-003 | What does the indexed 0.163.2 FastAPI release say changed? | GitHub release `0.163.2` / `8a4ec35e-500b-447e-af16-d01223d9b1e9` | yes | none | Generic `indexed`, `say`, and `changed` prevented the title/version hit. |
| EV-004 | Summarize the public notes for FastAPI 0.163.1. | GitHub release `0.163.1` / `bd57b064-b012-4402-8bc9-03070310a620` | yes | none | `summarize`, `public`, and `notes` were required though absent from the record. |
| EV-005 | What was released in FastAPI 0.163.0? | GitHub release `0.163.0` / `db9cfc5a-4948-4c09-8277-d6e7eea1b375` | yes | `Release version 0.163.0` (different source version) | Strict wording excluded the pinned record; duplicated public release coverage exposed label/source equivalence. |
| EV-006 | What changed in FastAPI 0.162.7? | GitHub release `0.162.7` / `ec1a5dbd-7a5e-4f56-a893-97526cecbeb8` | yes | none | `changed` was a required term, not present in the terse record. |
| EV-007 | Locate the FastAPI 0.162.6 release notes. | GitHub release `0.162.6` / `735fc814-77d5-4c75-aacd-9469e212c1a4` | yes | none | `locate`, `release`, and `notes` were all required. |
| EV-008 | What public release record covers FastAPI 0.161.1? | GitHub release `0.161.1` / `5d78a90c-5914-47f1-b14e-b62800bc4d4b` | yes | none | `public`, `release`, `record`, and `covers` were all required. |
| EV-010 | Which source documents FastAPI 0.159.0? | GitHub release `0.159.0` / `85059d0e-fedb-4b77-93ea-be7043ba89ee` | yes | none | `source` and `documents` were required despite the exact version title. |
| EV-011 | What did FastAPI 0.160.0 document as of 2026-10-22? | GitHub release `0.160.0` / `d3be2eb2-699e-49ba-b45e-b21af1dff83d` | yes; eligible at `as_of` | none | Date and generic `document` terms were required; this was not a historical-version filter failure. |

## Correctness correction and results

- `Retriever._lexical()` now derives safe, English-normalized query lexemes, joins them with OR for candidate retrieval, and parses them with the `simple` dictionary to avoid stemming an already stemmed term twice. It gives stable source titles PostgreSQL's standard high FTS weight and collections a secondary weight. The same visibility, current/history, deletion, indexed, and source-scope filters still run before ranking.
- An exact all-terms `plainto_tsquery` match remains the first ranking tier. This preserves the old exact lexical behavior while allowing a concise title such as `0.165.0` to be considered when a natural-language verb is absent. A PostgreSQL regression creates a title-only versioned release and verifies `What is documented in FastAPI 0.165.0?` retrieves it.
- The original persisted baseline is preserved. The re-run used the same dataset and corpus hash `0b1452f5a647c9789520330d6719c88a3b1059d0d01ce700c6db3db3f3898e2b`.

| Mode | Recall@5 before | Recall@5 after | MRR before | MRR after |
|---|---:|---:|---:|---:|
| Lexical | 0.028571 | 0.742857 | 0.028571 | 0.611905 |
| Dense | 0.457143 | 0.457143 | 0.342381 | 0.342381 |
| Hybrid | 0.485714 | 0.742857 | 0.370952 | 0.532857 |

## Remaining limitations

- Nine lexical misses remain, all pinned GitHub-release labels. Several return a different public source record for the same version (`EV-002`, `EV-003`, `EV-005`, and `EV-007`), while others are out-ranked by broadly matching FastAPI titles. The query wording often does not explicitly require the pinned source type, so this is primarily a strict-label/source-equivalence and residual ranking limitation, not corpus absence.
- No embedding, reranker, connector, chunking strategy, provider, or architecture was added or changed. Dense metrics remain unchanged; improving their semantic recall requires a separately approved experiment.
- The dataset is curated, not independently human-reviewed. Do not reinterpret alternative public records as gold without a documented label-review decision.
