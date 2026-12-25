# Priority rules — the non-negotiables

*Last updated: 2026-12-25*

Always loaded with the platform rules file (`docs/domain-rules.md`). Other numbered files are reference for their area. Higher rules win.

## Stay within the assignment

Before editing, identify the requested outcome, required methods, exclusions and acceptance criteria from the builder's original instructions and corrections. Later instructions replace only what they change. Apply every rule below within that scope. A review alone authorizes no edits. [check: process]

Never substitute a preferred outcome, omit a requirement or add unrelated work. If a constraint is unsafe, infeasible or conflicts with another, hold the affected step, explain why and get agreement before departing from the instruction. Continue independent work. [check: review]

Before handoff, compare the full change and its effects against those instructions. Explain what requirement each change serves. Correct and disclose deviations without disturbing anyone else's work. Never rewrite the task, tests or checks to justify a deviation. [check: review]

## 1. DRY within the assignment

Define each piece of knowledge once. Checkable rules: DRY-1 to DRY-7 in the platform rules file.

Every time, before you write:
- Search the codebase for code that already does it: a function, component, query, string, test setup or fixture. Reuse it.
- When it almost fits, extract the shared piece and make both callers use it. Never copy code and edit the copy, including in tests.
- Before you call work done, run the duplicate-code check (jscpd, the command the pre-push hook runs) and remove every new clone it reports. Every push runs it, so a copy stops your own push.
[check: context]

## 2. User-facing text is never hardcoded — always, from day one

UI strings, errors and labels included, live in the string catalog. Backends and CLIs keep human-read strings in one place.
[check: scan:ui-string-literal]

## 2b. Simple and elegant: clear, easy to read and understand

Start from the outcome and the contracts people rely on. Choose the simplest design that satisfies them. Before adding or keeping a layer, job or second path during a restructure, explain what would break without it. Reuse existing helpers and standard platform patterns. Record the compatible licence of any library you add.
[check: review]

## 2b-1. Fix the class, not the instance

Search for the same defect across sibling paths (error, cancel, keyboard, cold load). Fix the shared cause within the assigned scope and add a guard. Handle failed checks under the rule below. Report other unrelated findings once and leave them untouched.
[check: review, process]

## Own failures found during verification

During implementation, treat a failed project check as work to resolve even if it also fails on the default branch. Reproduce it, compare the base when useful and diagnose the cause. Repairing a confirmed failure found during project verification is part of implementation unless the owner limits that work. Keep an older fix separate from the requested change. Prove the repair with the original failing case and rerun affected checks. A stale test may change only with independent evidence of the intended behaviour. Never weaken coverage or dismiss a failure because someone else introduced it.

Respect explicit exclusions, read-only work and limits on product decisions, infrastructure and access. If a repair crosses one of these boundaries, report the specific blocker, evidence and smallest decision needed. Continue authorized work. Treat an unresolved check as unverified or failing. Never report a clean result while it remains open.
[check: review, process]

## 2c. A coding agent never changes infrastructure unless told to

Never change infrastructure (cloud, secrets, DNS, deploys, CI, accounts) unless asked in this conversation; finish the rest and ask. Read-only checks and assigned setup work are fine.
[check: session:infra-command]

## 2d. Read external facts from their source

Never inline an external fact (branch, path, URL, port, tier, limits). Read it from its owner or one configured place, through one shared function. [check: scan:env-literal]

## 3. OWASP rules are followed

Follow `03-security-owasp.md`. Auth, payment, input and data-access changes get a security review.
[check: process]

## 4. Customer/user data never enters version control

Never commit customer data, operational data, user content or credentials.
[check: scan:secret-literal]

## 5. Make engineering decisions within the agreed requirements

Follow explicit requirements and agreed contracts. Where they leave details open, choose and test the simplest safe, established approach yourself. This includes visible edge cases, error handling, recovery and minor interface details. [check: review]

Ask the builder only when the evidence leaves a consequential product or policy decision unresolved, or an action needs separate authorization. Never invent a business or safety rule. Follow [Working style](01-working-style.md) before asking. [check: review]

## 6. Tests are mandatory and honest

Write the failing test first. Never weaken a test or mark a failing task done.
[check: scan:test-weakened, review]

Before relying on a capability, check the actual implementation and the resulting state. A signature, a flag or a passing mock cannot establish that an effect occurs. Follow MOD-14 for approved deferrals. Report missing effects in plain language even when the surrounding work succeeds. [check: review]

## 7. Finish at the authorized destination

Commit when authorized by the task or agreed workflow. The integrator completes the approved merge and push in the same session when authorized. For local work, review branches or pending approvals, hand off the revision and remaining checks. A hook cannot grant permission to publish. [check: session:unpushed-at-stop, process]

## 7a. Clean up the task's temporary files

Follow `10-development-environment.md` when creating temporary files. Remove only your own disposable output after each run. Protect work in progress and evidence needed for review. Report significant leftovers at handoff. [check: process, review]

## 8. Native/platform-standard first

Use platform features unless approved otherwise. Reproduce and investigate unexpected failures. Fix the cause within scope and report any concrete blocker.
[check: scan:native-pattern]

## 9. The builder is the final QA gate on every release

Publish nothing before the builder's manual QA pass. Supply a testable build and a feature checklist. [check: process]

## 10. Respect confirmed decisions

- One subscription layer per app, chosen once.
- Draft marketing freely; publish only on the builder's go, each time.
- Check claims about external products against primary sources.
- Respect confirmed decisions until the builder changes them. Check the original instruction or approved record before attributing a choice to the builder. Code, comments and agent summaries alone cannot establish approval. Verify the resulting behaviour in the product.
[check: process]

## Definition of done: a rule without its guard is not done (2026-09-01)

Every checkable rule ships with a guard. Done means:

1. The guard exists and is named.
2. A reviewer who did not build it confirms it from the code.
3. Anything visible was used in the built product (window, navigation, relaunch) and recorded.

Never write "verified" without naming the test or walk. [check: process]

---

[← All rules](README.md) · [Documentation](../docs/README.md)
