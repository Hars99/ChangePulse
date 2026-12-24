# Phase 10 reliability stabilization

Approved after the Phase 10 audit. Keep public-source scope and the existing architecture. Preserve Phase 05 baseline runs and the original fixed dataset.

1. Keep the last indexed version query-visible while a replacement is being indexed; confirmed deletion still blocks old evidence immediately. Verify edit, failure, retry and deletion in PostgreSQL.
2. Recover metadata-only accepted Slack receipts after restart with a threaded resend notice; never store the original message. Recheck repository registration at processing time. Verify no duplicate notice on successful recovery and safe retry after post failure.
3. Describe bounded coverage and recorded sync age in API and Slack answers without implying repository-wide or real-time completeness.
4. Audit current evaluation labels and prepare independent PHP questions for human review. Do not fabricate support labels or publish two-repository quality metrics from unreviewed data.
5. Perform live PHP Slack verification only after a channel is configured. Stop before Phase 11.
