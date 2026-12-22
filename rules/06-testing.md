# Testing

*Last updated: 2026-12-22*

Read this when a task writes, changes or runs tests. Use the platform’s TEST rules. Keep all safety checks in force.

## The floor (always required)

- **TDD.** Identify the observable behaviour and the failure it would expose. Run the relevant tests. For a changed behaviour, reproduce the failure before the fix. For a refactor, characterize behaviour first. [check: process]
- **Cover distinct behaviours.** Start at the smallest public boundary that can prove the outcome. One test may cover several helpers or acceptance criteria. Test a helper directly when it has an independent contract or a failure the boundary test cannot isolate. [check: review]
- **Trace acceptance criteria to evidence.** Reuse existing tests. State each criterion in the test or its adjacent comment. The scanner checks for a reference. Use a criterion reference such as `AC-1` or the word `criterion` beside the test declaration. [check: scan:test-criterion-tag]
- **Never weaken a test to make it pass. Never mark a failing task complete. Never start the next task with the app broken.** The scanner detects common skip, focus and trivial assertion patterns. A reviewer checks removed assertions, changed expectations, snapshots, mocks and test selection. [check: scan:test-weakened, review]
- **Merge-gating tests are hermetic.** Isolate external services. Run live-service tests separately with explicit opt-in. [check: scan:hermetic-test]

## Verify a deferred effect

Exercise the real decision at the caller. Prove the allowed outcome still succeeds, the missing effect remains absent and no false receipt, permission, retry or success event appears. If the effect is required, prove the caller stops safely. When implementing the effect, replace the temporary absence expectation with evidence of the real effect. Keep every still-valid regression and review the changed expectation against the approved requirement. [check: review]

## What counts as coverage

A reviewer other than the author checks that each acceptance criterion has evidence and asks what would break if the implementation were wrong. For example, submit a form twice and verify one durable write. Counting occurrences of a function name cannot prove that outcome. Use a structural check for an actual structural rule, such as a forbidden import. Reject tautologies, assertions only about a mock and duplicate cases that catch the same defect. Use tables for cases that share setup and assertions. [check: review]

## Test-first for existing code

Trace the affected callers. Fill gaps in changed behaviour, downstream contracts and high-risk failure paths. Keep a regression test for each distinct defect. Before consolidating existing tests, show where each original assertion and failure mode remains covered. [check: process]

## Choose cases by risk

- **Negative tests.** Cover denials, invalid data and meaningful boundaries. Include a success control so that refusing everything cannot pass. [check: review]
- **Data variation.** Choose inputs that exercise different rules. For a normalized name, test meaningful whitespace and case boundaries together. Avoid repeating those cases in every screen that displays the name. [check: review]
- **Domain invariants.** Test each business invariant where it is enforced. Add integration coverage when the risk crosses a boundary. [check: review]
- **Localization robustness:** long strings, pseudo-localization, right-to-left when in scope, locale-correct dates and numbers. [check: review]
- **Accessibility tests:** labels, large text without clipping, contrast, touch target size. [check: review]
- **Interaction tests**, including leaving mid-action and returning to check what was saved. [check: review]
- **Client-side performance** (launch time, scroll stutter, memory leaks) and low connectivity for anything networked. [check: review]
- **Security tests** on sensitive code: abuse and load, injection (prompt injection where a model reads external text), wrong tenant or role refused at every endpoint. [check: review]
- **Migration forward/backward tests** on every schema change. [check: review]

## Verification discipline

Walk the affected journey in the built product with controlled data. Verify the real data path, permissions and durable effects where applicable. Record the verdict. Widen the walkthrough for changes affecting shared navigation, authentication or other journeys. Reserve a complete product walkthrough for release or a change that genuinely spans the product. [check: process]

## Failure paths

Test distinct responses and recovery decisions at the boundary that handles them. If three transport errors produce one retry decision, exercise the mappings together and prove the visible retry once. If an error changes permissions, persistence or compensation, cover it separately. [check: review]

## Done means used

For a screen or flow, use the actual entry point and controls. Verify the affected states, persistence and recovery. Save evidence of any visible change. Test relaunch when the state must survive it. [check: process, review]

## The build result is the truth — never an agent's word for it

Require proof, from an unskippable step, that the build or tests ran and passed; never a claim. What must happen lives in a hook, script or CI, not a reminder. [check: session:own-checks-at-stop, process]

## Changing a test is a decision made before the work, not during it

Never contort code to avoid a needed test edit.

- **Plan test changes against the approved behaviour before implementation.** [check: process]
- **Mid-implementation, a red test is a question, not a licence.** Stop and raise it; change it on purpose and record why. [check: process]
- **Every test change states the reason.** Explain what behaviour changed or how the replacement still catches the original defect. A failing run alone provides no justification. [check: review]
- **Use independent evidence for a shared contract.** Check the candidate with previously approved consumer examples. Keep the reference, test selection and verdict outside the implementation author’s control. Review intentional changes against the original requirement. [Protect module APIs](../docs/module-contracts.md) describes the optional guard. [check: process, review]

## Three nets, each for what only it can catch

- **Structure → a deterministic script.** Schema diffs and symbol graphs fail anything unapproved. [check: context]
- **Behaviour → tests.** [check: context]
- **Quality and justification → review judgment.** [check: context]

## Red main stops everything

When main fails, nobody starts new work until it passes, whoever broke it. [check: process]

## Cadence — verify everything, waste nothing

- **During development**, run focused tests. Review the changed behaviour once per task. For a shared-file edit, include evidence from affected callers. Let the configured gate decide the wider run. [check: process]
- **Parallel work.** Resolve overlapping ownership before parallel changes. Use separate worktrees and check memory before starting a second builder. Run at most two builders at once. [check: process]
- **One coordinator owns integration.** A background builder tests the changed behaviour. The coordinator uses the configured gate on the integrated revision. Avoid a manual whole-suite or whole-project type run before every commit, branch or merge. [check: session:full-run-once, process]
- **At the default branch**, follow `full_checks.where`. With `push`, the hook selects build and test scope. With `after-merge`, it defers the build and wider tests. A separate runner must check the merged revision or the scheduled deployment must run the checks before publication. A configuration value alone starts no runner. [check: process]
- **After a failure**, rerun every failure plus tests affected by subsequent changes. Use the full check when the last failure cannot be isolated or coverage is uncertain. Record the revision, scope, result and timings. Never report a focused pass as a complete suite. [check: session:full-run-once, process]

- **Parallel sessions do not share one mutable test database without coordination.** Give each stream its own data or schema, or sequence full runs and record unmerged migrations on the shared one. [check: process]

## Never re-run a proven paid pipeline as routine verification

Re-verify with the free suite, a mock run or existing records. A paid run needs **both** a concrete reason (major subsystem change, new stage, live connection nothing else verifies) **and** explicit sign-off. A dead credential may be deliberate; do not chase it. [check: process]

## Long runs: watchdog, don't wait

- Know a healthy run's length before starting.
- **Never pipe a long run through `tail` alone.** `tee` output to a file and give the person its path. [check: process]
- Build first, then test. A test run has no time limit, so a slow machine's healthy run is never killed. Judge a run that may be stuck by recent file activity (below). If you stop a hung suite, re-run without it and **say in your report that you skipped it.** [check: process]
- A suite that can hang is a defect; find the root cause, never skip it permanently.
- Bitmap checks read a **fixed region or a fixed sample** placed by the layout, never a pattern slid pixel by pixel across a render. [check: review]

## Proving a background run is alive

Prove it by **recent file activity on disk**, never process count or launch confirmation; watchdog that. Relaunch a dead run to review and resume its saved work; **never restart blindly.** Re-check a challenged status claim against primary evidence. [check: process]

## Fixtures the size of the real thing, and pressure past it

Use representative data in routine tests. Exercise real limits, overflow and slow responses where the risk occurs. Share expensive datasets across tests of the same contract. Run large load scenarios separately from fast examples and record which release checks cover them. Reproduce real data failures by improving the fixtures. [check: review]

## A stand-in must fail the way production fails

Every external-service stand-in can return the service's documented failures, not only success and a clean error: partial denial (a 403 even on listing), feature not on the plan, empty valid answer, malformed response. When a live defect hits an unreached handler, teach the stand-in that failure in the same fix. [check: review]

## Testing leaves no mess in anyone's inbox

- Send only to the project's listed test addresses, which a filter removes on arrival; never the builder's real address.
- Read test mail where the filter puts it; never change the filter. Add a new address to the filter before use.
- Trash anything that got past the filter when the pass ends.
- A scheduled job failing every run is a defect: fix it or switch it off with the builder's agreement, never hide its notices.
- Check the project's records (deploy state, test results) before calling an alert a live problem. [check: process]

---

[← All rules](README.md) · [Documentation](../docs/README.md)
