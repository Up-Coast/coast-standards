<!-- coast-standards: begin (this block is written by enforcement/adopt.py; edit outside it) -->
## Coast Engineering Standards — the standing rules, and the checks that enforce them

{{PRODUCT_AT_START}} follows the Coast Engineering Standards repository for **{{PLATFORM}}**, release `{{STANDARDS_COMMIT}}`. [Source and scope]({{STANDARDS_URL}}/rules/README.md).

Read these two documents on every task. The first sets priorities. The second contains the platform rules for this project.

{{PRIORITY_INPUT}}
{{PLATFORM_INPUT}}

### Task index

Read every matching guide in `{{RULES_DIR}}/` before planning the change. Recheck this list when the scope grows. Use the project's module map and recorded decisions for project-specific behaviour.

{{TASK_INDEX}}

### Enforcement

This project's checkable rules are in `{{RULES_DOCUMENT}}`. Reviews judge every change against exactly that file.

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
| `{{HOOKS_DIR}}/pre-commit` | Runs the scanner on the staged changes (every added line, including the doc-comment check), then the finish-time check (format, lint, types, direct tests) on the staged code files. Seconds when this session's finish-time check already passed them. |
| `{{HOOKS_DIR}}/commit-msg` | Requires a subject line under 100 characters. |
| `{{HOOKS_DIR}}/pre-push` | Runs the checks on what the push changed (see below). |
| `{{SESSION_HOOK}}` with `{{SETTINGS_FILE}}` | The Claude Code session hooks. They refuse edits to governing files, chained `cd` commands, infrastructure commands, `--no-verify`, force pushes, a commit while the scan is failing, ending a turn while your changed files fail their checks, a second whole test run or type check, and a deploy the builder did not ask for. |
| `{{STATE_DIR}}/ratchet-baseline.json` | The baselines (see below). |
| `{{CONFIG_FILE}}` | The switches and names: which rules, pre-push checks, linters and session hooks are off, and who to ask. It belongs to a person; an agent cannot write it. The number above counts what it switches off. |
| `{{STATE_DIR}}/platform`, `{{STATE_DIR}}/paths.json` (when present), `{{CHECKS_DIR}}/` | The platform, the project's paths, and the checks themselves. |

The pre-push hook runs:

- the build, with warnings treated as errors
- the tests
- the linter and the formatter
- the scanner, on everything added since the remote and on the whole tree
- the whole-tree doc-comment count (advisory only)
- jscpd: no duplicated code outside tests, ever (there is no allowance for existing copies)
- the protected-main ruleset check

What runs depends on what the push changed:

- **Documents only:** none of the code checks.
- **Code:** the linter and formatter on the changed files, and the tests of the modules that depend on the change.
- **The checks themselves:** everything.
- **Work branches only** (the push names no default branch and no tag): no check runs. Pushing a work branch is a backup of work in progress and nothing more: push it every time you commit, compiling or not, but the work is finished only when it is merged into the default branch and pushed there, in the same session. The push to the default branch checks every commit it brings in.

### Where the checks run

- **When you end your turn:** format, lint, types and the direct tests of the files you changed in this session must pass (`own-checks-at-stop`). Fix what fails, or say plainly what you could not fix and why.
- **On the push to the default branch:** `full_checks.where` in `{{CONFIG_FILE}}` decides. `push`: every check on what the push changed. `after-merge`: the quick checks, plus the finish-time check on changed files it has not passed; the build and the whole test suite run after the merge on another machine.
- **The whole suite runs once per set of commits.** Never start a second whole test run or whole type check on commits that already had one; `full-run-once` refuses it. Run the failed tests and the tests related to what changed.
- **Deploy only when the builder's latest message asks for it.** Otherwise merge to the default branch, stop, and say in one line that the work is merged and not deployed. `deploy-needs-ask` refuses the rest. The one exception is a command the owner listed in `deploy.test_commands` for device testing: run it straight from your work, then say in one line what you deployed.
- **Decide the version before you cut any build or release.** Work out what changed since the last release and pick the version by the scheme in `versioning` in `{{CONFIG_FILE}}`. {{VERSIONING}} The build number is a separate counter that rises on every upload; it is never part of the version and never the patch number. A product that has not launched publicly is never 1.0 or higher.
- **A red default branch comes first.** When the session starts with `The default branch is RED on record`, fix that before other work.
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
