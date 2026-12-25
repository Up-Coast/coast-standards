<!-- coast-standards: begin (this block is written by enforcement/adopt.py; edit outside it) -->
## Coast Engineering Standards

Use the project's installed {{PLATFORM}} rules from [release {{STANDARDS_COMMIT}}]({{STANDARDS_URL}}). Read `{{PRIORITY_DOCUMENT}}` and `{{RULES_DOCUMENT}}` at the start of every task. Resolve paths from the repository root. Read the project’s module map and local instructions for the code you touch.

Before planning, open each matching guide in `{{RULES_DIR}}/`. Revisit the list when scope changes.

{{TASK_INDEX}}

Document each module and named function as you work. Follow the [project documentation guide]({{STANDARDS_URL}}/docs/project-documentation.md). Refresh the local reference with `python3 "{{CHECKS_DIR}}/project_docs.py" --write` after source edits. Verify user instructions in the product.

Apply the priority rule on failed checks. A failure on the default branch establishes when it occurred. Diagnose, repair and verify it within the authorized scope, or state the concrete blocker. Keep unrelated fixes separate. Verify each module through its public API and check that consumers cannot reach its internals.

Check the actual effects of functions you rely on. Follow MOD-14 for deferred work. On adoption or audit run `python3 "{{CHECKS_DIR}}/project_docs.py" --deferred`. Report missing effects without starting unrelated features.

### Check the change

- Respect the builder's original instructions, corrections and exclusions. Resolve routine details yourself. Review the full diff and its effects against those instructions, including anything the builder said to leave alone.
- Read `full_checks.where` in `{{CONFIG_FILE}}`. Confirm `git config --get core.hooksPath` points to `{{HOOKS_DIR}}`. Report missing tools, rules or hooks. A new clone needs its own hook setup.
- Test the observable result at the smallest useful boundary. Reuse existing coverage. Check a relevant failure path. Report evidence for each acceptance criterion.
- Before a long build or test run during adoption or a refactor, run `python3 "{{CHECKS_DIR}}/check_rules.py" --preflight --platform {{PLATFORM}}` from the project root. Resolve staged, pending and tree findings together. Recheck after final edits. A tree-only pass cannot verify a commit.
- From the repository root, before handing off uncommitted changes, run the following on the checkout. Include failures and unverified results in the handoff. These commands include changes made by others in the same checkout.

```sh
python3 "{{CHECKS_DIR}}/check_rules.py" HEAD WORKTREE --platform {{PLATFORM}}
python3 "{{CHECKS_DIR}}/own_checks.py" --worktree
```

- The first command scans changes since HEAD. The second runs the configured format, lint, type and direct test checks on changed code. It exits 0 when they passed, 1 when one failed and 2 when nothing was judged (a time limit, a busy lock, an interruption, selected tests that ran nothing). `NOT JUDGED` is not a pass: the commit is refused until the files are judged. Run the command the refusal prints and report the result. For committed work use the actual commit and push results. A clean working tree says nothing about an earlier commit.
- Run the configured Git hooks. With `after-merge`, the push prints the build and the wider tests as `PENDING`, and nothing schedules them unless this project set up a runner. Say which runner exists, or that none does, and report the pending checks. A local pass alone cannot establish release readiness.
- Before a deploy with pending checks, run `python3 "{{CHECKS_DIR}}/nightly.py" verify` in a clean checkout of the default branch's exact remote commit. It never pulls and never deploys. Only `VERIFIED <commit>` (exit 0) authorizes deploying that commit.
- Installed checks are not a compliant project. A baseline permits the existing problems it counts, and a commit is judged on the lines it adds. Never report this project as compliant because the installer finished or a scan passed. Report what was measured, what changed and what is still not verified. No rule sets a module count, and a count of folders is never a count of modules.
- On an Xcode project, the hook prints which tests it selected and why (`gate: tests —`) and the simulator they ran on (`tests: destination —`). Report both as printed. Use the simulator the builder chose for this machine: `python3 "{{CHECKS_DIR}}/xcode_destination.py" list` prints how to choose one. Keep a simulator's id out of every tracked file. Never boot, shut down, erase or delete a simulator another session may be using.
- Claude Code session hooks do not run in Codex. Protect the installed checks, hooks, settings, exceptions and baselines. Never weaken or skip checks. Follow the project's review requirements and the owner's instructions about merging, infrastructure and deployment.
<!-- coast-standards: end -->
