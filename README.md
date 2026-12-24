# ChangePulse — Codex-ready foundation

> **Status:** Phases 01–06 are implemented locally: public ingestion, retrieval, cited answers, Slack transport, a reproducible evaluation runner, and a local operator dashboard.

## Product in one sentence

ChangePulse is a continuously updated engineering-knowledge assistant that helps developers recover project context and understand changes through Slack, while measuring retrieval quality, evidence support, and freshness.

## V1 in scope

- Public GitHub repository metadata: issues, pull requests, releases, and selected markdown documentation.
- Public official engineering documentation / changelogs where permitted.
- Polling-based incremental ingestion with idempotent updates and deletions; optional **verified** webhooks for repositories we control.
- Dense + lexical retrieval, fusion, citations and supported/unsupported answers.
- A Slack bot that answers questions using public indexed sources.
- An evaluation dataset, benchmark runner, and useful dashboard for retrieval and freshness.

## Deliberately outside V1

- Private GitHub repository ingestion; broad Slack message ingestion; company-wide OAuth/multi-tenant SaaS.
- Automatic vulnerability scanning, code editing, PR creation, auto-merging, or claims of exploitability.
- Multi-agent swarms, full repository code analysis, and automatic production deployment of changes.
- Claims of zero-data-egress while calling external hosted models or posting answers to Slack.

## Documentation map

| File | Use |
|---|---|
| `AGENTS.md` | Persistent Codex instructions automatically recognized at repository root |
| `GOALS.md` | Scope, outcomes and release gates |
| `PLANS.md` | Dependency-ordered implementation phases |
| `PROMPTS.md` | Copy/paste prompts for controlled Codex sessions |
| `docs/PRD.md` | Personas, workflows and acceptance criteria |
| `docs/ARCHITECTURE.md` | Component boundaries and data flow |
| `docs/ENGINEERING_RULES.md` | Implementation and review standards |
| `docs/SECURITY.md` | Privacy and access boundaries |
| `docs/DATA_MODEL.md` | Proposed core database entities |
| `docs/INGESTION_AND_RETRIEVAL.md` | Sync and RAG mechanics |
| `docs/EVALUATION.md` | Dataset, metrics and reproducibility |
| `docs/CONTRACTS.md` | Initial internal and public API contract proposals |
| `docs/adr/` | Architecture decisions |
| `harness/build/` | Small, independently testable Codex phases |

Nested `AGENTS.md` files add instructions for the folders in which Codex works. `PLANS.md`, the docs, and phase files are **not** automatically required by Codex; root instructions explicitly reference them.

## Local development (Phases 01–02)

Copy `.env.example` to `.env` if you need to override the documented local defaults. It contains no real credentials.

```powershell
docker compose up -d
Push-Location apps/api
uv sync --dev
uv run alembic upgrade head
uv run uvicorn app.main:app --reload
```

In another terminal, the health endpoints are available at `http://127.0.0.1:8000/healthz` and `http://127.0.0.1:8000/readyz`.

```powershell
Push-Location apps/web
npm.cmd install
npm.cmd run dev
```

The web foundation is served at `http://localhost:3000`. It intentionally displays empty states until later phases provide real sync and evaluation data.

Run the offline API checks with:

```powershell
Push-Location apps/api
uv run ruff check .
uv run mypy .
uv run pytest
```

The database migration test requires an explicitly named disposable `changepulse_test` database through `CHANGE_PULSE_TEST_DATABASE_URL`, loaded by the same `Settings()` loader as the main URL. Configure it locally in `.env` or the process environment; never put credentials in commands or commit them. The test fixture rejects any other database name and never falls back to the development database.

## Public-source sync (Phase 02)

Phase 02 synchronizes only the fixed public allowlist: `fastapi/fastapi` releases, issues, and pull requests, plus the official FastAPI release-notes URL. Configuration cannot replace those sources with arbitrary URLs or repositories. No GitHub token is required for the bounded local command.

From the repository root, run one metadata-only sync pass:

```powershell
$env:PYTHONPATH = "$PWD;$(Join-Path $PWD 'apps/api')"
uv run --project apps/api python -m services.ingestion.cli --run-id local-sync-001
```

Reuse the same `--run-id` after an interrupted command. The worker records a retryable job state and replays safely; it does not log source bodies. Re-run with a different run ID for an ordinary poll. Inspect current public source state locally with:

```powershell
docker compose exec -T postgres psql -U changepulse -d changepulse -c "SELECT source_type, count(*) AS current_records FROM sources JOIN source_versions ON source_versions.source_id = sources.id WHERE source_versions.is_current AND NOT source_versions.is_deleted GROUP BY source_type ORDER BY source_type;"
```

Routine tests use fixtures and never require the public network. Once `CHANGE_PULSE_TEST_DATABASE_URL` points to the dedicated `changepulse_test` database, run `uv run pytest tests -q` from `apps/api` to include PostgreSQL persistence checks.

## Index and query (Phase 03)

After a sync, index only new current versions; already indexed versions are not rebuilt:

```powershell
$env:PYTHONPATH = "$PWD;$(Join-Path $PWD 'apps/api')"
uv run --project apps/api python -m packages.rag.cli
```

The query API supports `lexical`, `dense`, and `hybrid` modes. It uses deterministic local hashing embeddings for the baseline and returns only citations built from stored source metadata. Provider choice is explicit: `CHANGE_PULSE_GENERATION_PROVIDER=echo` is the local deterministic default; set it to `gemini` with `GEMINI_API_KEY`, or `groq` with `GROQ_API_KEY`. The Groq adapter uses the pinned `CHANGE_PULSE_GROQ_MODEL=openai/gpt-oss-20b` and strict JSON-schema output. A missing or failed selected provider returns a safe failure; it never silently falls back to another provider.

For `POST /api/v1/query`, provide `source_scope` explicitly, for example `["fastapi/fastapi"]` or `["php/php-src"]`. Only one repository can be queried at a time, and it must be active in the operator registry. Questions naming one indexed code symbol use its exact symbol chunk; a symbol outside the bounded index abstains.

Query responses and Slack answers include a bounded-coverage note with the oldest recorded repository stream sync time where available. This timestamp does not establish that every upstream issue, PR, release or code file was covered. The initial code sample remains five reviewed files per repository. During an edit, the last indexed version stays searchable until its replacement is indexed; confirmed deletion removes the old answer evidence immediately. On a Slack worker restart, accepted work lost from memory receives a threaded request to resend when the bot reconnects. The original question is never stored in the job receipt.

Phase 03 now uses the CPU-local `sentence-transformers/all-MiniLM-L6-v2` model (384 dimensions) for the production index/query path. The migration resets only derived chunks and `indexed_at`; rerun the index command after upgrading. `GEMINI_API_KEY=` is the supported unprefixed credential name in `.env`; no other credential is required.

## Continuous public ingestion and source-aware indexing (Phase 04.5)

The configured public scope includes the FastAPI repository, FastAPI release notes, and the allowlisted Pydantic changelog. Query requests can select one or more configured scopes: `fastapi/fastapi`, `fastapi/official-docs`, and `pydantic/official-docs`; arbitrary repositories and URLs remain rejected.

Run one sync-to-searchable pass. Every completed committed source sync triggers incremental indexing of eligible changed versions:

```powershell
$env:PYTHONPATH = "$PWD;$(Join-Path $PWD 'apps/api')"
uv run --project apps/api python -m services.ingestion.cli --once
```

For local polling, use `--watch`; its interval is the bounded `CHANGE_PULSE_INGESTION_POLL_INTERVAL_SECONDS`. The worker takes PostgreSQL advisory and local process locks before each pass, so another process or thread skips an overlapping run. Failed upstream passes retry with bounded exponential backoff using the existing ingestion retry limit. A restarted worker safely replays unfinished records and reindexes versions whose `indexed_at` remains unset.

Official HTML documentation is normalized into heading-aware text with code blocks and explicit links retained. `CHANGE_PULSE_CHUNK_SIZE_WORDS` and `CHANGE_PULSE_CHUNK_OVERLAP_WORDS` configure chunking; short releases, issues, and pull requests retain one `record` citation where possible, while document citations use stable `heading:<slug>` locators.

After changing chunk configuration or normalization behavior, rebuild derived local index data without refetching sources or changing canonical source records:

```powershell
$env:PYTHONPATH = "$PWD;$(Join-Path $PWD 'apps/api')"
uv run --project apps/api python -m packages.rag.cli --rebuild
```

## Slack public-data assistant (Phase 04)

For Slack retrieval, register an approved public repository and its unique Slack channel through the operator-authenticated `/api/v1/operator/repositories` API. The allowlist is `fastapi/fastapi` and `php/php-src`. Disabled or unmapped channels receive a clarification. Public PHP ingestion can run before its Slack channel exists; a channel is needed only for Slack questions. Restart the Slack worker after changing runtime settings; registry lookups themselves are live.

For another repository channel, invite the installed ChangePulse bot and copy that channel's `C...` ID. Register it with `POST /api/v1/operator/repositories` using JSON `{"repository":"php/php-src","slack_channel_id":"C..."}` (or another approved repository) and the server-only `X-ChangePulse-Operator-Token` header. Use the real channel ID locally; do not put the token in a committed command or document. The PHP channel was registered and a live cited mention succeeded on 2026-12-24; this local mapping persists in PostgreSQL. Start the Socket Mode worker whenever you want the bot to answer, then check the threaded reply, citation, acknowledgement time and answer time separately.

To run a bounded PHP sync and incremental index from the repository root, use:

```powershell
$env:PYTHONPATH = "$PWD;$(Join-Path $PWD 'apps/api')"
uv run --project apps/api python -m services.ingestion.cli --once --repository php/php-src
```

Use `--watch --repository php/php-src` for continuous polling. Run a separate `--watch --repository fastapi/fastapi` process for FastAPI; the existing PostgreSQL advisory lock prevents overlapping passes. The worker reports only metadata counts. Inspect source and cursor counts through the authenticated operator reporting API. The default-branch record stores the current commit and its upstream commit timestamp; the observation timestamp tracks when the worker saw that pointer. Bounded listings do not prove a release, issue, or pull request was deleted, so they never trigger a tombstone from absence alone.

## Bounded public code evidence (Phase 09)

Apply migrations with `uv run --project apps/api alembic upgrade head` from the repository root, then run the documented `--once --repository` command for each approved repository. The code stream checks five fixed core files per repository at one pinned default-branch SHA. It rejects a file above 300,000 bytes or a combined snapshot above 1,200,000 bytes, and never accepts user-provided paths. A repeated head skips file requests. File changes are versioned and indexed; an exact selected-file 404 confirms a deletion. Code citations link to commit-pinned GitHub lines. Python symbols and PHP runtime C symbols are extracted with basic parsers; PHP-language symbol parsing has deterministic fixture coverage.

The selected FastAPI files are `fastapi/applications.py`, `fastapi/routing.py`, `fastapi/params.py`, `fastapi/dependencies/utils.py`, and `fastapi/encoders.py`. The selected PHP runtime files are `Zend/zend_API.c`, `Zend/zend_hash.c`, `main/main.c`, `ext/standard/basic_functions.c`, and `sapi/cli/php_cli.c`. Answers about other files must remain uncertain. The code stream does not clone repositories or execute source text. Historical links are preserved per source version; old records created before the migration only have a backfilled URL because their earlier links were not stored.

After changing the code symbol parser, refresh only current code chunks with `uv run --project apps/api python -m packages.rag.cli --reindex-code` from the repository root with the documented `PYTHONPATH`. Each file's old chunk set remains searchable until its replacement transaction commits. This command does not refetch source files.

GitHub's repository issues listing also contains pull requests. ChangePulse uses the public GitHub issue search restricted to `is:issue` so a bounded page contains actual issues; incomplete search responses fail without advancing the cursor.

The development Slack bot uses Bolt Socket Mode for exactly one configured test workspace. It treats Slack as a question transport only: it does not ingest Slack history, and it retrieves only the existing allowlisted public source index.

Create and install a Slack app in that workspace with these bot scopes: `app_mentions:read`, `chat:write`, and `im:history`. Subscribe it to the `app_mention` and `message.im` bot events. Enable Socket Mode and create its app-level token with `connections:write`. Set these values only in your local `.env`: `SLACK_BOT_TOKEN`, `SLACK_APP_TOKEN`, `CHANGE_PULSE_SLACK_TEAM_ID`, and `CHANGE_PULSE_SLACK_APP_ID` (plus the optional bounded `CHANGE_PULSE_SLACK_QUEUE_SIZE`).

Apply migrations, then run the dedicated worker from the repository root:

```powershell
$env:PYTHONPATH = "$PWD;$(Join-Path $PWD 'apps/api')"
uv run --project apps/api alembic upgrade head
uv run --project apps/api python -m services.slack.bolt_app
```

For the first manual smoke test, invite the installed app to a test channel and send a channel mention:

```text
@ChangePulse What changed in FastAPI 0.160.0?
```

Bolt acknowledges the event after the identity check, durable event-ID receipt, and local enqueue; retrieval and generation then occur in the bounded background worker. The worker replies only in the originating thread (or DM), with clickable backend-validated citations. `slack_query_jobs` records event identifiers and acknowledgement/answer latency separately, but never persists message text. A replayed event ID receives no second model call or Slack reply.

For a live verification, confirm the app is installed in the selected test workspace, Socket Mode is connected, the four Slack variables above are supplied by the runtime settings loader, and the bot is invited to the test channel. Send the channel mention, measure acknowledgement and threaded-answer latency separately from `slack_query_jobs`, then open each returned public citation. Do not run this against a workspace or channel that has not been explicitly configured for the demo.

## Local operator dashboard (Phase 06)

The dashboard reports only persisted, redacted public-source metadata and evaluation results. It neither reads source bodies nor exposes credentials. The FastAPI reporting endpoints require `X-ChangePulse-Operator-Token`; configure the same non-empty `CHANGE_PULSE_OPERATOR_TOKEN` through the backend and Next.js **server** runtimes. Never name it `NEXT_PUBLIC_*`.

Start the API and dashboard in separate terminals after applying migrations. `CHANGE_PULSE_API_BASE_URL` is optional and defaults to `http://127.0.0.1:8000` for the Next.js server.

```powershell
$env:PYTHONPATH = "$PWD;$(Join-Path $PWD 'apps/api')"
uv run --project apps/api uvicorn app.main:app --reload

Push-Location apps/web
npm.cmd run dev
Pop-Location
```

This BFF is intended for one local operator. Before exposing the dashboard beyond a trusted local network, add real browser-facing authentication and a deployment review; the server-side reporting token must remain server-only.

## Reliability evaluation (Phase 05)

The fixed, versioned `packages/evaluation/datasets/fastapi_public_v1.jsonl` dataset contains 40 curated cases over the current allowlisted FastAPI and Pydantic public corpus. It includes exact, paraphrased, cross-source, historical, multi-evidence, unanswerable, and prompt-injection cases. Each answerable case pins gold source-version and chunk identifiers; labels are independent of retrieval predictions and still require independent human review before portfolio claims.

Run and export a retrieval-only experiment (no LLM call):

```powershell
$env:PYTHONPATH = ".;../.."
Push-Location apps/api
uv run python -m packages.evaluation.cli --output ../../harness/evaluation-retrieval.json
Pop-Location
```

For a deterministic generation-path smoke test, explicitly select the local evidence echo provider:

```powershell
$env:PYTHONPATH = ".;../.."
Push-Location apps/api
uv run python -m packages.evaluation.cli --generation-provider echo --generation-concurrency 2 --output ../../harness/evaluation-echo.json
Pop-Location
```

Groq is never selected implicitly. An operator may deliberately use `--generation-provider groq`; it loads the runtime credential only through `Settings()` and uses at most four concurrent requests with one bounded HTTP-429 retry. Reports persist run configuration, corpus/dataset hashes, per-case metadata-only outcomes, latency, retrieved identifiers, provider failures, and aggregate metrics in PostgreSQL. They intentionally retain neither source bodies nor generated answer text. Citation validity and gold-evidence support are automated separately; semantic answer relevance and unsupported claims remain nullable review fields unless an invented citation proves a finding.

## Reality check

No GitHub, Slack, or model tokens are present or required for Phase 01. Targets in docs are goals, not measured results.
