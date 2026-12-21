## Tests (TEST)

- **TEST-1** Name the acceptance criterion in the test or its adjacent comment. [check: scan:test-criterion-tag]
- **TEST-2** Merge-gating tests fake every outside service; live tests never block a merge. [check: scan:hermetic-test]
- **TEST-3** Cover every acceptance criterion with an automated assertion that fails when its behaviour breaks. Reuse an existing test where it proves the outcome. [check: review]
- **TEST-4** Fixtures match real data's size and mess (overflowing lists, truncating names), and fakes return real failures (403, 404, empty, unreachable, slow). [check: review]
- **TEST-5** Exercise empty, oversized, slow and missing data where each distinct risk arises. Verify each affected screen handles its own limits. [check: review]
- **TEST-6** Cover distinct outcomes of outside calls, including refusals, timeouts and malformed responses. Verify each visible recovery path once per distinct behaviour. [check: review]
- **TEST-7** Exercise the affected flow in the built product. Verify visible changes, saved data and recovery where applicable. Record the evidence. [check: process, review]
