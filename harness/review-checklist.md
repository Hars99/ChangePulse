# Review checklist at each Codex phase boundary

- [ ] Changed files are within current phase scope.
- [ ] Scope/privacy boundary is preserved: V1 public sources only.
- [ ] No secrets, private source content, raw prompts or Slack histories in logs.
- [ ] Idempotency, deletion/update and source attribution tests exist where relevant.
- [ ] Correct time semantics, source filtering and validated citation IDs.
- [ ] User-visible errors and explicit abstention for insufficient evidence.
- [ ] No unapproved dependence on external credentials during CI.
- [ ] Tests actually run, with commands and failures recorded.
- [ ] Docs and ADRs reflect material code decisions.
- [ ] No fabricated evaluation metrics or invented deployment status.
