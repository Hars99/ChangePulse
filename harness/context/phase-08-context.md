# Phase 08 context — public PHP ingestion

The Phase 07 Slack mapping is separate from source collection. The PHP repository does not need a Slack channel before ingestion. The Phase 08 CLI accepts only the fixed public allowlist and selects one repository per polling worker. Cursor names include the repository, while the existing worker serializes runs with a PostgreSQL advisory lock and indexes committed changed records.

The adapter now polls PHP releases, issues, pulls, and the default branch head. FastAPI retains its two approved official documentation streams. The head is a versioned metadata source with a canonical commit tree URL. A head poll is unconditional because a repository metadata ETag cannot prove the branch pointer has not moved. A branch rewind is ordered by when it was observed; the commit timestamp remains the upstream timestamp. Each observed pointer transition receives a unique stored version even if the branch returns to a previous SHA. Historical `as_of` claims about the exact branch pointer are limited because GitHub's current metadata endpoint does not establish when a pointer changed.

Initial live public API checks resolved the PHP head and, at the configured one-page/20-item bound, returned five actual GitHub issues separately from pulls. PostgreSQL was healthy inside Docker, but the host `Settings()` database URL initially failed password authentication for `changepulse_test`. That initial blocker and the later fix are recorded below. No PHP Slack channel test or source-code parsing was attempted.

## Verification completed after local database configuration

The operator configured both URLs locally. `Settings()` now loads the test URL; the integration fixture checks the parsed database name is exactly `changepulse_test`. The focused ingestion PostgreSQL tests passed (6), and the full API suite passed (61). No `.env` contents or URLs were printed.

The first persisted PHP sync created and indexed 41 versions. Its replay created zero. Metadata inspection showed zero PHP issues: GitHub's repository issues endpoint had returned a bounded page filled by pull requests. The adapter was corrected to use the public search endpoint with `repo:php/php-src is:issue`, rejecting incomplete search results. A bounded live search returned 20 PHP issues. The next sync created and indexed those 20 issues; its replay created and indexed zero. Current indexed counts are 1 default-branch record, 20 issues, 20 pull requests, and 20 releases, with 127 current chunks. This verifies PHP collection and replay against the main local PostgreSQL database. Code parsing and a PHP Slack-channel demo remain later-phase work.

A read-only lexical query for `PHP` with the `php/php-src` scope returned five results, all with PHP canonical GitHub URLs.
