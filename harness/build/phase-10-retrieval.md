# Phase 10 — repository-scoped retrieval and evidence checks

Phase 09 indexed bounded public code evidence but broad lexical ranking missed exact `zend_hash_find` and buried `jsonable_encoder`. Phase 10 resolves an explicitly named code symbol from indexed symbol locators before general ranking. It also resolves explicitly named FastAPI and PHP releases from their exact records. Missing or ambiguous explicit entities yield no answer evidence. The same public, repository, current/historical, deletion and indexed-version filters apply to exact lookup.

Direct API queries require explicit allowlisted source scopes. A query may name at most one repository; disabled repositories are rejected before answer generation. Slack retains its one-channel-per-repository mapping and its clarification path for unmapped or cross-repository requests.

Verify exact code-symbol retrieval, wrong-scope isolation, pending edits, historical edits, confirmed deletion, API scope validation and disabled-repository rejection against deterministic fixtures and PostgreSQL. Run Ruff, mypy and the routine suite. Inspect exact-symbol lookup on the existing public index without generating a hosted answer.

Limits: this phase does not add broader code coverage, an LLM fact checker, thread memory or a general semantic relevance guarantee. Citations remain server validated; a cited chunk still requires support review for factual claims.
