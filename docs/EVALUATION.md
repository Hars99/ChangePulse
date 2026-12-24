# Evaluation plan — prove quality, don't decorate a dashboard

## Dataset (target 30–50 human-reviewed cases before portfolio release)
Use a pinned source snapshot and a versioned dataset in JSONL/CSV. Each case includes: ID, question, source scope, time window/as-of, gold source IDs, supported key facts, answerability, category and reviewer status.

Coverage: direct fact questions, "what changed?" temporal questions, documented why, unanswerable questions, outdated vs current versions, ambiguous multi-source evidence, missing/contradictory sources, injection attempts.

No answer leaked from future release notes into historical gold cases. Fix dataset after review; do not rewrite cases to improve displayed scores.

## Metric definitions
- `Recall@5`: fraction of expected gold evidence IDs retrieved in top 5; state whether averaging per-question or micro. Provide both where useful.
- `MRR`: reciprocal rank of the first relevant result, averaged over answerable cases.
- `Citation validity`: proportion of citations that resolve to retrieved source and correct locator (automated check), with separate human support review.
- `Grounded support rate`: human review of evidence-backed claims over a sampled subset; optionally LLM judge as **supplemental**, not truth.
- `Abstention`: on gold-unanswerable cases, whether system refuses unsupported assertions.
- `Freshness`: per-event update-to-observed and observed-to-searchable distribution, including p50/p95.
- `Latency`: API p50/p95 and breakdown retrieval/LLM on documented hardware/concurrency.
- `Cost`: model token usage * current configured prices when available; mark estimates and assumptions.
- `Regression`: compare fixed cases and baseline settings; link to failing items, not just aggregate number.

## Experiments
1. Lexical vs dense vs hybrid retrieval with identical sources/questions and top-k budget.
2. Change/reindex vs stale baseline on a controlled fixture update.
3. Current vs historical questions with explicit source timestamp filters.
4. If adding reranking or agent tools, run ablation and report added latency/cost.

## Baseline thresholds (goals, not facts)
- Initial goal: Recall@5 >= 0.80 on validated answerable cases; adjust only with explanation.
- Citation identifier resolution 100% (technical invariant); source support must be separately human-reviewed.
- 0 intentional secret disclosure / 0 private-source ingestion in automated public V1 security tests.
- At least one reported regression or failure analysis; do not cherry-pick all passing examples.

## Reports and reproducibility
Each run records dataset version/hash, git revision, model, embeddings, source snapshot, retrieval parameters, latency/cost settings. Produce per-case JSON/CSV plus dashboard summaries. Never present target values as actual metrics.

## Implemented local runner (Phase 05)

`packages/evaluation/datasets/fastapi_public_v1.jsonl` is a fixed 40-case JSONL dataset. Every answerable row pins gold source-version and chunk identifiers from the local public corpus; retrieval runs do not call a model. The runner evaluates lexical, dense, and hybrid retrieval at five results, records per-case ranks/latency, and stores macro Recall@5 and MRR over answerable cases only. Unanswerable cases are reported separately and never contribute automatic retrieval successes.

Phase 10 reliability audit: preserve the fixed V1 dataset and its original corpus-specific runs. Against the later local corpus, `EV-021` references a missing chunk and `EV-030`–`EV-033` refer to superseded documentation versions without `as_of`; the dataset has no PHP repository scope. Do not present a rerun on this changed corpus as two-repository quality until those labels and new PHP cases receive independent source review in a separately versioned dataset. See `harness/context/phase-10-reliability.md`.

`evaluation_runs` and `evaluation_case_results` retain the dataset/corpus hashes, configured retrieval model and mode, metadata-only result identifiers, aggregate metrics, provider failure category, and nullable usage fields. No source body, question text, generated answer, token, or credential is written to reports by the runner. Run metadata is suitable for a future read-only dashboard but Phase 05 adds no evaluation mutation endpoint or UI.

Generation is opt-in only. `echo` is deterministic for replay tests; `groq` is an explicitly selected external provider with bounded concurrency (1–4) and one retry only for HTTP 429. A failure remains a recorded failure: the runner never reports an echo result as a successful Groq outcome. The current generator interface does not expose provider token counts or cost, so those fields are deliberately recorded as unavailable rather than estimated.

Automated citation validity verifies that a returned citation resolves to a retrieved chunk. Automated gold-evidence support verifies the cited source version is among a case's pinned expected evidence. Neither proves the answer's semantic relevance or that every claim is supported; those fields remain nullable until a reviewer records a judgement. An invented citation is automatically invalid and recorded as an unsupported-claim finding.
