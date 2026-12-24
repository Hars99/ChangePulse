# Phase 06 context — 2026-12-04

## Delivered

- `apps/api/app/reporting.py` provides a read-only reporting service over persisted PostgreSQL metadata.
- `apps/api/app/main.py` exposes authenticated source and evaluation report endpoints. The token is runtime-only `CHANGE_PULSE_OPERATOR_TOKEN`, presented as `X-ChangePulse-Operator-Token`.
- `apps/web/lib/operator-api.ts` is server-only. It calls the authenticated FastAPI API and does not export the token to browser code.
- `apps/web/app/api/operator/dashboard/route.ts` is a no-store BFF route. `apps/web/app/page.tsx` is dynamic server-rendered so it evaluates runtime operator configuration at request time and renders persisted source, sync, evaluation, metric, and failure data or an honest unavailable state.
- Reporting represents each stored evaluation run separately by run ID, date, dataset version, and corpus snapshot. `provider_kind` distinguishes a hosted provider from deterministic/retrieval-only work; no deterministic result is presented as hosted-model quality.

## Verification

- Next lint and production build passed.
- Ruff and mypy passed across 43 Python source files.
- Authorization/reporting unit tests passed (3).
- Dedicated `changepulse_test` integration suite passed (11), including persisted reporting data.
- Full test suite against the dedicated test database passed (52). The only warning is the existing FastAPI/Starlette TestClient deprecation warning.

## Runtime status and manual checks

- Safe Settings-only presence checks reported no configured operator token and no complete Slack test-workspace configuration. `.env` was not opened or printed.
- Consequently, live dashboard/BFF data, Slack Socket Mode, acknowledgement latency, answer latency, and live citation verification remain pending.
- For a local dashboard smoke test, supply the same operator token to the backend and Next.js server runtimes, start the API and `npm.cmd run dev` in `apps/web`, then open the local dashboard. Never expose the token as `NEXT_PUBLIC_*`.
- For Slack, configure the documented Socket Mode app for exactly one test workspace, invite the bot to a test channel, start `services.slack.bolt_app`, then send `@ChangePulse What changed in FastAPI 0.160.0?`. Verify the threaded citation and record the two latencies separately from `slack_query_jobs`.

## Local dashboard integration verification addendum

- Required server-only configuration: `CHANGE_PULSE_OPERATOR_TOKEN` for FastAPI `Settings()` and the same variable for the Next.js server process. `CHANGE_PULSE_API_BASE_URL` is optional, non-secret, and otherwise defaults to `http://127.0.0.1:8000`. Do not use a `NEXT_PUBLIC_*` name.
- On 2026-12-04, presence-only checks found no FastAPI token, no Next.js server token, and no Next.js base URL override. `.env` was not inspected.
- FastAPI loopback responses: `/healthz` 200, `/readyz` 200, `/api/v1/sources` without token 503, and `/api/v1/evals/runs` without token 503. The 503 is intentional because no operator token is configured. The 401 invalid-token path remains covered by automated tests but needs a configured token for a live HTTP check.
- Next.js BFF loopback response: `/api/operator/dashboard` 200 with `state=unconfigured`; its response had no token-named JSON property. Real PostgreSQL dashboard rendering remains pending the required server-only token configuration.

## Operator authentication debug addendum

- Reporting accepts only `X-ChangePulse-Operator-Token`; it does not implement `Authorization: Bearer` authentication.
- On 2026-12-04, the API Settings loader reported a configured operator token without revealing it. An internally constructed correct-header request returned 200 with 233 public sources, 2,271 indexed chunks, and 6 evaluation runs; a headerless request returned 401.
- The pre-existing BFF returned `unavailable` while the API was healthy. Its environment was not inspected. After restarting only that local Next.js process with the Settings-loaded token passed internally and the default local API URL, the BFF returned `ready` with the same persisted aggregate counts and no token-named JSON property.
- If configuration changes, restart Next.js with the same server-only operator token as FastAPI. Never use `Authorization: Bearer` for these endpoints or a `NEXT_PUBLIC_*` token variable.

## Live Slack smoke-test preflight addendum

- On 2026-12-04, `Settings()` presence-only checks found all Socket Mode values absent: `SLACK_BOT_TOKEN`, `SLACK_APP_TOKEN`, `CHANGE_PULSE_SLACK_TEAM_ID`, and `CHANGE_PULSE_SLACK_APP_ID`.
- Per the live-test rules, the Socket Mode worker was not started and no Slack API/Socket Mode connection was attempted. Consequently there is no live acknowledgment, answer, citation, or duplicate-event observation.
- Configure the four names locally for one installed test-workspace app after enabling Socket Mode, app-level `connections:write`, bot scopes `app_mentions:read`, `chat:write`, `im:history`, and bot events `app_mention`, `message.im`. Then run the documented worker and channel mention smoke test.

## Boundaries retained

- No new source connectors, LLM providers, private repositories, public mutation endpoints, agent framework, or architecture were added.
- The dashboard reads public aggregate metadata and redacted evaluation outcomes only; source bodies, Slack text, answers, prompts, and secret material remain outside the reporting response.
