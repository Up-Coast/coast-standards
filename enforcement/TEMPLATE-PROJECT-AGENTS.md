<!-- coast-standards: begin (this block is written by enforcement/adopt.py; edit outside it) -->
## Coast Engineering Standards

Use the project's installed {{PLATFORM}} rules from [release {{STANDARDS_COMMIT}}]({{STANDARDS_URL}}). Read `{{PRIORITY_DOCUMENT}}` and `{{RULES_DOCUMENT}}` at the start of every task. Resolve paths from the repository root. Read the project’s module map and local instructions for the code you touch.

Before planning, open each matching guide in `{{RULES_DIR}}/`. Revisit the list when scope changes.

{{TASK_INDEX}}

Document each module and named function as you work. Follow the [project documentation guide]({{STANDARDS_URL}}/docs/project-documentation.md). Refresh the local reference with `python3 "{{CHECKS_DIR}}/project_docs.py" --write` after source edits. Verify user instructions in the product.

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

- The first command scans changes since HEAD. The second runs the configured format, lint, type and direct test checks on changed code. For committed work use the actual commit and push results. A clean working tree says nothing about an earlier commit.
- Run the configured Git hooks. With `after-merge`, the runner must still verify the candidate before deployment. Identify the runner and report any outstanding checks. A local pass alone cannot establish release readiness.
- Claude Code session hooks do not run in Codex. Protect the installed checks, hooks, settings, exceptions and baselines. Never weaken or skip checks. Follow the project's review requirements and the owner's instructions about merging, infrastructure and deployment.
<!-- coast-standards: end -->
