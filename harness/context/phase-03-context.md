# Phase 03 context — 2026-11-17

- Chunks use pgvector `vector(64)` and PostgreSQL `tsvector`; hashing embeddings are deterministic and local, not a measured semantic-quality model.
- Indexing is per source version in one transaction: chunk insertions and `indexed_at` publication commit together; unchanged indexed versions are skipped.
- Current search filters public/current/non-deleted/indexed versions before ranking. Historical `as_of` selection is implemented using the latest source version per source at the requested upstream timestamp; if retained history is incomplete it cannot prove historical coverage.
- RRF combines lexical and exact cosine rankings with stable chunk-ID tie-breaking. Hybrid abstains when lexical evidence is absent to avoid treating a hashing-vector nearest neighbor as adequate evidence.
- Citations are server-built from stored source/chunk metadata. Generator citation chunk IDs are validated against the retrieved evidence set. Gemini was not configured or called.
- Remaining gap: Phase 03-specific PostgreSQL integration coverage for historical edits/deletions and interrupted indexing is not yet implemented; only local smoke verification was run for the new retrieval path.

## Closure attempt
- Runtime Settings accepts `GEMINI_API_KEY` (and the legacy prefixed name) without opening `.env` directly. The Gemini value was never inspected.
- The trained local model is `sentence-transformers/all-MiniLM-L6-v2`, which is expected to produce 384-dimension embeddings. Migration `20261117_0004` intentionally invalidates only derived chunks and index timestamps so indexing and querying use one dimension/model.
- Docker Desktop became unavailable before PostgreSQL reindex, integration, and live Gemini verification could complete. Restore the Docker Linux engine, run `uv run alembic upgrade head`, rerun the documented index CLI, then run the PostgreSQL and live API/Gemini checks before considering Phase 03 closed.

## Closure verification results
- Docker recovery allowed the 384-dimension reindex. Derived chunks and `indexed_at` are the searchable publication boundary: `Indexer.index_pending` inserts all chunks then sets `indexed_at` in the same transaction; `Retriever._eligible` requires that timestamp plus public/current/non-deleted status before ranking.
- `GEMINI_API_KEY` was detected by Settings without disclosure. The live provider path returned a sanitized 503; no fallback was counted as Gemini success.
- The test database continues to pass existing ingestion persistence tests, but Phase 03-specific edit/delete/as-of/interrupted-index integration tests remain an explicit gap.

## Final verification — 2026-11-18
- `tests/integration/test_rag_pgvector.py` closes the PostgreSQL gap with one atomic fixture covering version replacement, exact lexical/dense/hybrid version IDs, current versus `as_of` history, confirmed deletion, interrupted indexing rollback, and idempotent retry publication. It passed against the PostgreSQL/pgvector test database.
- Searchability is decided in `packages/rag/core.py`: `Indexer.index_pending` writes all chunks then sets `source_versions.indexed_at` inside the same transaction. `Retriever._eligible` includes only public current non-deleted indexed versions for present-time search, or the latest source version at/before `as_of` that is non-deleted and indexed. As with the original design, missing retained history cannot establish past publication state.
- Local quality result: Ruff passed; mypy passed for 25 source files; routine tests passed 18; explicit integration tests passed 5 (13 deselected). The existing FastAPI/Starlette `httpx` deprecation warning remains.
- Live Gemini did execute with runtime-loaded credentials and public retrieved evidence. `gemini-2.0-flash` returned `gemini_http_error` / upstream 404. The API's safe `ProviderFailure` mapping exposes this as 503. A 404 is non-transient, so no retry or successful Gemini citation check was claimed. Configure a model available to the local key and rerun one answerable public-evidence query to close that external provider check.

## Gemini model refresh — 2026-11-18
- `v1beta/models` listed `gemini-3.8-flash` with `generateContent`; it is now the Settings and adapter default. `.env.example` declares the non-secret override as `CHANGE_PULSE_GEMINI_MODEL=gemini-3.8-flash`.
- The runtime query used a temporary process-only `CHANGE_PULSE_GEMINI_MODEL=gemini-3.8-flash` setting, because the repository rule prohibits inspecting `.env`. Update that exact setting locally if an existing override retains `gemini-2.0-flash`.
- A real local `POST /api/v1/query` asked `What changed in 0.161.1?` with indexed public FastAPI release-note evidence. It returned safe `gemini_http_error` as HTTP 503 and no citation. As the provider generated no answer, citation verification remains pending; no fallback was treated as success.

## Minimal Gemini diagnostic — 2026-11-20
- A minimal plain-text/no-tools `v1beta generateContent` request loaded the existing key only through `Settings`. `gemini-3.8-flash` returned upstream HTTP 402 / `RESOURCE_EXHAUSTED`. No secret or raw provider data was disclosed.
- This is not the requested 503 fallback condition, therefore `gemini-3.5-flash-lite` was not tried. Restore available Gemini generation capacity (for example the project quota or billing allocation) and rerun the cited-answer smoke test to close the live-provider check.

## Groq cited-answer attempt — 2026-11-20
- Groq is an explicit provider choice via `CHANGE_PULSE_GENERATION_PROVIDER=groq`; it uses `GROQ_API_KEY` only through Settings and defaults to `CHANGE_PULSE_GROQ_MODEL=openai/gpt-oss-20b`. The adapter sends public retrieved evidence only, declares no tools, requests strict JSON-schema output, and continues to rely on `AnswerService` for citation-ID validation.
- The real local API request for `What changed in FastAPI 0.161.1?` used dense public evidence retrieval but failed safely before generation: outward API response HTTP 503 / `groq_http_error`. A separate sanitized adapter diagnostic established upstream HTTP 403. No answer or citation was emitted or claimed verified.
- Restore authorization for the Groq API key/project and selected model, then repeat the single local cited-answer smoke test. The no-fallback behavior is intentional: an explicitly selected Groq failure must remain visible.

## Groq rerun — 2026-11-20
- The environment-selected Groq provider was loaded through Settings without inspection. It selected `openai/gpt-oss-20b` but again returned safe HTTP 503 / `groq_http_error` and no citation. The previously captured upstream 403 authorization blocker remains unresolved.

## Groq repeat check — 2026-11-20
- A third runtime-settings-only local API check had the same outcome: Groq selection was correct, while generation still returned safe `groq_http_error` with no answer or citation.

## Groq key comparison — 2026-11-20
- Fresh runtime Settings key comparison against the masked Console reference returned `new_key_matches=false`; no request was made and no key material was disclosed.

## Groq key precedence check — 2026-11-20
- The normal and environment-override-free Settings loads both failed the masked-key comparison, with no override detected. The key mismatch is therefore in the `.env` value parsed by Settings; no key material was shown.

## Correction: Groq masked-key comparison — 2026-11-20
- The masked suffixes in the user-provided `.env` and Groq Console screenshots match. An earlier visual transcription error invalidates the preceding false-match and precedence conclusion; it must not be used to diagnose the configured key.

## Groq transport diagnosis — 2026-11-20
- Direct runtime-settings requests to both `/openai/v1/models` and minimal `/openai/v1/chat/completions` returned HTTP 403 from `Server: cloudflare` with `text/plain` responses, no `Via`, and no request IDs. No JSON error/type or HTML gateway marker was available under the safe diagnostics rule.
- Identical edge rejection on both requests means the live blocker precedes model selection, structured output, retrieval evidence, and API-route logic. The remaining unknown is the Cloudflare/Groq rejection reason (account/key policy versus network/source-IP/security policy). Do not claim Groq model authorization until the edge allows a direct request.

## Groq mobile-network comparison — 2026-11-20
- The same direct diagnostics from a mobile network also returned Cloudflare 403 text responses for both models and chat endpoints, with different edge ray IDs and no request IDs. This materially reduces the likelihood that the original local network caused the block; Groq/account/key/security policy is the more likely remaining class of cause.

## Groq SDK transport isolation — 2026-11-20
- Official `groq` SDK `1.7.0` was confirmed from the user's Colab output and used ephemerally. With the key loaded only through Settings, its minimal completion returned HTTP 200. The app query still failed safely through its `urllib` adapter.
- An SDK request using the app's exact strict JSON schema, system instruction, and public retrieved evidence also returned HTTP 200. This clears the key, endpoint, model, structured payload, and evidence envelope; it identifies the adapter's HTTP transport as the difference. The direct SDK structured result had zero citation IDs, so a successful cited answer has not yet been established.

## Phase 03 completion — Groq SDK cited answer — 2026-11-20
- `groq==1.7.0` is now a pinned application dependency and the Groq adapter uses its official SDK transport. Runtime key loading remains exclusively through Settings. The adapter retains strict JSON output/no tools and maps short provider-visible aliases back to backend-controlled stored chunk IDs; unknown aliases still fail `AnswerService` validation.
- Retrieval now includes `sources.title` and `sources.collection` in lexical matching/ranking alongside chunk text. This permits an indexed release number in source metadata, its collection identity, and a documented change in the chunk to jointly satisfy a lexical query without relaxing public/current/deleted/indexed filters.
- `0.161.1` was not answerable from its retrieved passages and was recorded as a retrieval miss. The replacement hybrid query `FastAPI 0.160.0 breaking changes` retrieved two exact `0.160.0` release chunks. The live API response was grounded (Groq / `openai/gpt-oss-20b`, HTTP 200, 14,359 ms) with stored `chunk:1` and `chunk:0` citations at the official release URL.
- Opened-source verification confirmed the cited release explicitly describes applying parameter models' `extra` configuration to sibling/submitted fields and lists it as a breaking change. Final routine tests passed 23; PostgreSQL integration tests passed 5. Phase 03 is complete; Phase 04 remains unstarted.
