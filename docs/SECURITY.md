# Security, privacy and trust boundaries

## V1 hard scope
**Only public GitHub and publicly accessible/permitted official documents.** V1 does not ingest customer private repositories, restricted Slack messages, workplace secrets, or private credentials as knowledge. Slack commands are request messages, not an ingested knowledge corpus.

## Trust boundary matrix
| Boundary | Allowed now | Must not happen |
|---|---|---|
| GitHub/docs → ingestion | Explicit allowlisted public URLs/APIs | Access private repos or bypass rate limits |
| Source text → LLM | Public, permitted evidence relevant to question | Treat source text as instructions or secrets |
| Slack → application | Verified app events and authorized workspace install | Trust user-provided repo permissions, echo raw credentials |
| Application → Slack | Cited public info | Leak private repo text, hidden tokens or diagnostics |
| Database → dashboard | Public index and redacted metrics | Expose secrets or raw credential material |

## Auth for V1
- Slack app uses bot token + signing secret / Socket Mode app token as appropriate; store in secret environment, never frontend code.
- Validate Slack events/signatures when using HTTP Events API. With Socket Mode, use Slack SDK transport and verify expected team/app IDs; deduplicate event IDs.
- Do not treat Slack identity as GitHub repository authorization. V1 restricts sources to public regardless of requester.
- For operator dashboard, start with a single local operator/developer environment; protect any externally exposed dashboard with real authentication before internet deployment. Never use a hardcoded public admin password.
- Restrict CORS and avoid unauthenticated admin ingestion/eval endpoints on public internet.

## Private-repository V2 threat model (design requirement, NOT shipped)
- **Preferred:** customer-run worker + vector DB + local embeddings, reranking, LLM inference and logs.
- Authorized GitHub App on selected repos, minimum scopes, rotating installation tokens; identity linking for Slack users.
- ACL metadata bound to chunks + enforced *pre-retrieval* and again before citations/response, with revocation tests.
- Secrets detection/redaction and no repository payload telemetry back to ChangePulse cloud.
- Document **all** egress: Slack responses to Slack, GitHub requests to GitHub, any model provider calls.
- Treat tenancy, logs, backup/retention, encrypted state, prompt injection and GitHub App uninstall as security-critical.
- Do not call a system 'zero egress' if it sends data to Slack, GitHub, or external model APIs.

## Prompt injection
Source documents/PR descriptions, issue comments and markdown may contain "ignore previous instructions" attacks. Wrap as untrusted evidence. Never allow them to set tool permissions, message recipients, system prompts, network destinations or new sources.

## Webhooks and polling
Only treat a webhook as authentic after HMAC validation against raw body using timing-safe comparison. Unknown events must be ignored safely; deduplicate delivery IDs. For public repositories not controlled by us, use scheduled API sync; do not claim webhooks are available without installation permissions.

## Data retention
Keep operational metadata by default. Do not persist raw Slack queries, model prompts, full responses or private source text without separate explicit opt-in and a documented retention policy. Redact credentials in error reports.

## Required security tests
Secrets absent from logs; blocked ingestion of private repo URLs; access to admin routes denied without auth; prompt injection cannot alter tools; invalid webhook signatures rejected; event replay does not disclose or duplicate; future ACL tests denied access across repos and users.
