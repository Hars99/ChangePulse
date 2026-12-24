# Codex instructions — Next.js dashboard

Inherits root `AGENTS.md`. Read `docs/PRD.md`, `docs/CONTRACTS.md`, `docs/SECURITY.md`.
- UI is a simple read-only evaluation and sync-status dashboard, not a code editor or generic chat app.
- Prefer clear tables for failed cases, source links, sync lag and retrieval comparisons.
- Never embed Gemini/GitHub/Slack secrets or DB credentials in browser bundles.
- No fake production metrics or placeholder numbers without explicit "sample" label.
- Accessible responsive components with loading, empty, error, stale and partial-data states.
- Fetch only from authenticated API; do not bypass backend domain rules.

<!-- BEGIN:nextjs-agent-rules -->

## This is NOT the Next.js you know

This version has breaking changes — APIs, conventions, and file structure may all differ from your training data. Read the relevant guide in `node_modules/next/dist/docs/` (resolved from this file's directory; in monorepos the `next` package may not be visible from the repo root) before writing any code. Heed deprecation notices.

This block is written and re-added by `next dev` — verify at `node_modules/next/dist/server/lib/generate-agent-files.js`. Removing it from a diff only re-creates the uncommitted change; committing it with your work keeps the tree clean.

<!-- END:nextjs-agent-rules -->
