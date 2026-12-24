# PHP evaluation candidates — review required

These are candidate questions from currently indexed public records, not approved gold labels or measured answer quality. IDs refer to the local corpus observed during the Phase 10 reliability pass; verify the linked public passage and refresh identifiers in a new versioned dataset after source changes. A human reviewer should write the expected supported facts, answerability, source/version/chunk set, and review rationale independently of retrieval results.

| Candidate question | Public source | Current source-version ID | Candidate chunk ID |
|---|---|---|---|
| What specific change is documented for PHP 8.6.1? | [PHP 8.6.1 release](https://github.com/php/php-src/releases/tag/php-8.6.1) | `2d143cc0-e4f6-4429-b235-d804c34ce62d` | `024d312e-88e7-4d8f-8afb-0f242ca061da` |
| What does `zend_hash_find` do in the indexed PHP runtime implementation? | [Zend hash implementation, lines 2908–2917](https://github.com/php/php-src/blob/e062369a24ae0f91d7b13c2c58c22a59b6917646/Zend/zend_hash.c#L2908-L2917) | `17e09bd1-40c1-4bf5-a7e1-b66f64cdcc5f` | `c31be50b-6422-47b1-a0a1-ca4d1c968c09` |
| Which behavior does the `array_splice()`/foreach-by-reference report describe? | [PHP issue 26456](https://github.com/php/php-src/issues/26456) | `2d9668ea-a520-4c6d-b40d-7451b0e1a259` | `daa3b432-dfe1-40f4-a356-5f904e1f81e4` |
| What failure is reported for `bzero_aligned()` on AArch64? | [PHP issue 26442](https://github.com/php/php-src/issues/26442) | `3d51bd22-0550-4d0e-b178-db8b16e96676` | `8d47b9de-398e-4b03-8d7a-5f0238ff9b14` |
| What addition is proposed by the `array_flatten()` PR? | [PHP PR 25908](https://github.com/php/php-src/pull/25908) | `a2c6c2fd-feda-42d7-be31-94a1e184b9c1` | `aadc891d-dd86-441a-a885-d7ff7c81cfd8` |

Review questions about the *current runtime* separately from reports and PR proposals: an issue or open PR does not prove that a behavior is implemented. Add independently reviewed paraphrase, historical, multiple-evidence, and unanswerable PHP cases before calling a 30–50 case set representative of both repositories. Preserve `fastapi_public_v1.jsonl` and its baseline metrics.
