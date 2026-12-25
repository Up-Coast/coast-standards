<!-- coast-standards: begin (this block is written by enforcement/adopt.py; edit outside it) -->
## Coast Engineering Standards — the standing rules, and the checks that enforce them

{{PRODUCT_AT_START}} follows the Coast Engineering Standards repository for **{{PLATFORM}}**, release `{{STANDARDS_COMMIT}}`. [Source and scope]({{STANDARDS_URL}}/rules/README.md).

Read these two documents on every task. The first sets priorities. The second contains the platform rules for this project.

{{PRIORITY_INPUT}}
{{PLATFORM_INPUT}}

### Task index

Read every matching guide in `{{RULES_DIR}}/` before planning the change. Recheck this list when the scope grows. Use the project's module map and recorded decisions for project-specific behaviour.

{{TASK_INDEX}}

Document each module and named function as you work. Follow the [project documentation guide]({{STANDARDS_URL}}/docs/project-documentation.md). Refresh the local reference with `python3 "{{CHECKS_DIR}}/project_docs.py" --write` after source edits. Verify user instructions in the product.

Apply the priority rule on failed checks. A failure on the default branch establishes when it occurred. Diagnose, repair and verify it within the authorized scope, or state the concrete blocker. Keep unrelated fixes separate. Verify each module through its public API and check that consumers cannot reach its internals.

Check the actual effects of functions you rely on. Follow MOD-14 for deferred work. On adoption or audit run `python3 "{{CHECKS_DIR}}/project_docs.py" --deferred`. Report missing effects without starting unrelated features.

### Enforcement

Apply `{{RULES_DOCUMENT}}` within the assignment. Respect the builder's original instructions, corrections and exclusions. Resolve routine details yourself. Review the full diff and its effects against those instructions, including anything the builder said to leave alone.

{{WRITING_GUIDES}}

**Rules enforced by a check: {{ENFORCED}} of {{TOTAL}}** in that document{{SWITCHED_OFF}} (partly {{PARTLY}}, advisory {{ADVISORY}}, reviewer {{REVIEW}}, process {{PROCESS}}, switched off {{OFF}}, still open {{OPEN}}).

Each rule is in one of these groups:

| Group | What holds the rule |
|---|---|
| **machine** | A check refuses the change: the rules scanner (`{{CHECKS_DIR}}/check_rules.py`), the platform's linter with the shipped config, a tool the pre-push hook runs (jscpd, warnings-as-errors, gh-ruleset), or a git or Claude Code hook. |
| **partly** | A check and a reviewer share the rule, or one of the rule's checks is switched off in the config. |
| **advisory** | The scanner reports it, but nothing fails. |
| **reviewer** | Only a reviewer can judge it. Every review returns one row per rule, with evidence. |
| **process** | The pipeline or a named person holds it. |
| **switched off** | Every check that held it is off in `{{CONFIG_FILE}}`. Nothing enforces it until a person turns a check back on. |

### What will refuse you

The files below define the checks. They are GOVERNING: you may not edit them.

| File | What it does |
|---|---|
| `{{HOOKS_DIR}}/pre-commit` | Runs the scanner on the staged changes (every added line, including the doc-comment check), then the finish-time check (format, lint, types, direct tests) on the staged code files. Seconds when this session's finish-time check already passed them. A check that reaches no verdict (`NOT JUDGED`) refuses the commit and prints the command that judges the files. |
| `{{HOOKS_DIR}}/commit-msg` | Requires a subject line under 100 characters. |
| `{{HOOKS_DIR}}/pre-push` | Runs the checks on what the push changed (see below). |
| `{{SESSION_HOOK}}` with `{{SETTINGS_FILE}}` | The Claude Code session hooks. They refuse edits to governing files, chained `cd` commands, infrastructure commands, `--no-verify`, force pushes, a commit while the scan is failing, ending a turn while your changed files fail their checks, a second whole test run or type check, and a deploy the builder did not ask for. |
| `{{STATE_DIR}}/ratchet-baseline.json` | The baselines (see below). |
| `{{CONFIG_FILE}}` | The switches and names: which rules, pre-push checks, linters and session hooks are off, and who to ask. It belongs to a person; an agent cannot write it. The number above counts what it switches off. |
| `{{STATE_DIR}}/platform`, `{{STATE_DIR}}/paths.json` (when present), `{{CHECKS_DIR}}/` | The platform, the project's paths, and the checks themselves. |

### Where the checks run

Read `full_checks.where` in `{{CONFIG_FILE}}` before choosing commands. Keep each test tied to an observable result. Reuse coverage that already proves the criterion.

- **Before a long build or test run during adoption or a refactor**, run `python3 "{{CHECKS_DIR}}/check_rules.py" --preflight --platform {{PLATFORM}}` from the project root. Resolve the staged, pending and tree findings together. Recheck after the final edits. A tree-only pass cannot verify a commit. Keep the real hooks enabled.
- **While working**, run the tests that prove the change. Before commit and at the end of a turn the hooks check format, lint, types and direct tests for changed code.
- **On a default-branch push**, the pre-push hook checks the diff and, for code changes, runs the whole-tree scanner, duplication check, lint and formatting. It checks branch protection and runs the project's own hooks. A work-branch push alone provides no evidence of a passing gate.
- **With `push`**, the default-branch gate also runs the build and tests selected by the change. A change to the checks or a manifest can select the whole project.
- **With `after-merge`**, the push does not run the build or the wider tests and prints them as `PENDING`. It checks changed code without a recorded finish-time pass. Nothing schedules the pending checks unless this project set up a runner or a nightly schedule: say which one exists, or say that none does. A push alone cannot confirm that the later checks ran.
- **Before a deploy with pending checks**, run `python3 "{{CHECKS_DIR}}/nightly.py" verify` in a clean checkout of the default branch's exact remote commit. It never pulls and never deploys. Only `VERIFIED <commit>` (exit 0) authorizes deploying that commit. Report `NOT VERIFIED` and the pending line as they are printed.
- **Reuse recorded results.** Run failures and tests affected by subsequent edits. Let the configured gate decide when wider checks are necessary.
- **`NOT JUDGED` is not a pass.** A check that timed out, waited on a busy lock, was interrupted or ran no selected test proved nothing. The commit is refused until the files are judged: run the command the refusal prints (`own_checks.py --staged` or `--worktree`; exit 0 passed, 1 failed, 2 not judged) and report the result.
- **Installed checks are not a compliant project.** A baseline permits the existing problems it counts, and a commit is judged on the lines it adds. Never report this project as compliant because the installer finished or a scan passed. Report what was measured, what changed and what is still not verified. No rule sets a module count, and a count of folders is never a count of modules.
- **On an Xcode project**, the hook prints which tests it selected and why (`gate: tests —`) and the simulator they ran on (`tests: destination —`). Report both as printed. Use the simulator the builder chose for this machine: `python3 "{{CHECKS_DIR}}/xcode_destination.py" list` prints how to choose one. Keep a simulator's id out of every tracked file. Never boot, shut down, erase or delete a simulator another session may be using.
- **Respect the assigned destination.** A stop reminder cannot authorize a push or merge. For local or review-only work, hand off the revision and outstanding checks.
- **Deploy only when the builder asks.** The only standing exception for an agent is an authorized device test command in `deploy.test_commands`. Respect any narrower instructions. Report what actually ran.
- **Decide the version before you cut any build or release.** Work out what changed since the last release and pick the version by the scheme in `versioning` in `{{CONFIG_FILE}}`. {{VERSIONING}} The build number is a separate counter that rises on every upload; it is never part of the version and never the patch number. A product that has not launched publicly is never 1.0 or higher.
- **Report a failing default branch.** Investigate and repair it only when the assignment covers that work. Keep all required checks in place.
- **The session hooks load only when Claude Code is opened in this project's folder.** If this session did not start with `Coast Engineering Standards — what this session is held to:`, none of them run. Tell the builder in one line to reopen Claude Code in the project's folder. The git hooks still run on commit and push, and the commit runs the finish-time check on the staged code files.
- **When checks are slow,** do not work around them. Tell the builder the options, which are theirs to choose: `full_checks.where: after-merge`, `own_checks.off`, `own_checks.seconds`, or a dated entry in the exceptions file.

See [Where the checks run]({{STANDARDS_URL}}/docs/where-the-checks-run.md).

### Baselines

A baseline is a count of existing problems that may only go down. `{{STATE_DIR}}/ratchet-baseline.json` holds:

- the scanner's baselines
- for a repository that already had problems when it adopted the standards: `build-warnings`, `lint-findings`, `format-findings`, and `tests-missing` if there is no test target yet

Each baseline has a deadline. After its deadline, the check blocks.

**When a count FELL,** the push is refused until the baseline is lowered. Record it yourself:

1. Run `adopt.py <project> --lower-baselines` from the standards repo. It writes only `ratchet-baseline.json` and only ever lowers a count.
2. Commit the baseline file together with your change.

Do not hand this to a person. Raising a count or moving a deadline is a person's decision.

### When a check is wrong

- Never use `--no-verify`.
- Never edit the files above.
- Say in plain words that the check is wrong, then stop. Name the check (use its name from the list below) and say why.

There is a way to excuse a check (a door), and it is {{OWNER}}'s to open, not yours. To excuse a check, {{OWNER}} adds an entry to this file:

    {{EXCEPTIONS_FILE}}
    {"exceptions": [
      {"seat": "build", "reason": "the build needs env vars this checkout has not got",
       "who": "{{OWNER}}", "when": "{{TODAY}}", "until": "{{UNTIL}}"}
    ]}

- An entry skips one named check until its `until` date. The seat names are `build`, `tests`, `lint`, `format`, `rules-scan`, `doc-comments`, `jscpd`, `own-checks`, `gh-ruleset` and `full-run-once`.
- Every push prints who excused the check and why.
- The check starts refusing again on the day the entry expires.
- An entry with no `until` is ignored.
- The file is GOVERNING, so an agent cannot write it. A wrong check is {{OWNER}}'s decision, never a reason to bypass it.
<!-- coast-standards: end -->
