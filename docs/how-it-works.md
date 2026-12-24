# How it works

*Last updated: 2026-12-24*

## When the checks run

| When | What runs | How long |
|---|---|---|
| An AI coding agent saves a file | The scanner, on that file | Under a second |
| An AI coding agent ends its turn | Format, lint, types and the direct tests of the files it changed | Seconds to minutes; the tests are stopped after `own_checks.seconds` |
| You commit | The scanner, on the lines you added, and a commit-message check | Seconds |
| You push to the default branch | The pre-push hook's checks, on what the push changed (see below) | Seconds for documents; the affected build and tests for code |
| After the merge, when `full_checks.where` is `after-merge` | The whole set of checks, once per commit, on a runner you set up or by hand with `nightly.py verify` | The project's full build and test suite |
| Each night, when scheduled | Check the default branch, report a failure or use an explicitly configured fixer, deploy when green | Nothing when the commit already passed |

The pre-push hook runs: build, tests, linter, formatter, the scanner, duplicate-code detection, and a check that your main branch is protected on GitHub. With `full_checks.where: after-merge`, the build and the tests leave the push and run after the merge instead.

With the default settings, everything runs on your machine and a refusal never leaves it. [Where the checks run](where-the-checks-run.md) covers the other setups, their costs, and the nightly deploy.

## A push only checks what it changed

Before running anything, the pre-push hook works out the scope of the push.

| Scope | When | What runs |
|---|---|---|
| **none** | Only documents or other prose changed | The scanner on added lines, and the protected-branch check. No build, tests, linter, formatter or duplicate-code check. |
| **files** | Code changed | The linter and formatter on the changed files. The build and tests for the affected modules (see below). |
| **all** | The checks themselves changed (a check, a linter config, a baseline, the package manifest), or `COAST_STANDARDS_SCOPE=all` is set (CI sets it) | Everything. |

How "affected modules" is worked out:

| Platform | Unit | What runs |
|---|---|---|
| Swift package | Package targets | Changed targets, targets that depend on them, and their tests |
| Android | Gradle modules | Each affected module's build and tests |
| Web | npm workspaces | Affected workspaces; jest or vitest run only the tests that import the changed files |
| Python | Imports | Test files whose imports reach the changed code |
| Xcode project | Project targets | The whole build. The test targets that depend on the changed targets, when the project file and a shared scheme prove them; otherwise the whole scheme, with the reason printed ([Xcode projects](options.md#xcode-projects)) |

- A changed file that belongs to no module runs everything.
- Type checkers (`tsc`, `mypy`) always check the whole program.

## The scanner

Most rules catch a literal in the wrong place. Examples:

- User-facing text typed into a screen instead of a strings file.
- A colour or font size typed into a view instead of the theme.
- A password in code, or a plain `http://` address.
- A `sleep` on the main thread.

The scanner has a list of these patterns per platform. It checks the lines you added. It knows the file's kind (screen, test, theme, strings catalog) and applies only the patterns that fit. It does not analyse program structure.

## Your platform's linter

Where a good linter exists (SwiftLint, detekt, ESLint, ruff), the installer ships a config with the relevant rules on. The pre-push hook runs it. You may edit that config; the installer will not overwrite your edits.

## Duplicate code

`jscpd` finds copied blocks of code. Copies that existed at install are recorded. A push is refused only if it adds a new one.

## Baselines: existing problems in an older project

A baseline is a count of existing problems that may only go down. The installer records one for existing build warnings, linter and formatter findings, duplicated blocks, and some scanner checks.

- Each baseline has a deadline, 90 days after install by default (`ratchet_days`).
- Before the deadline, the count may stay the same or fall, never rise.
- After the deadline, the count must be zero.
- Only a person can move a deadline.

Baselines live in `.coast-eng-standards/ratchet-baseline.json`. Duplicated code has no baseline: the push refuses every copy outside tests.

Tool baselines (warnings, linter, formatter) can also store a count per file. With those, a scoped push is judged only on the files it rebuilt or linted. Without them, that check runs on the whole project, and the hook tells you which re-measure (`adopt.py --measure-tools`) enables the scoped run.

## How each rule is enforced

Every rule in your `docs/domain-rules.md` is labelled with what enforces it:

| Label | Meaning |
|---|---|
| Enforced by a check | A check refuses the change. |
| Advisory | The scanner reports it. Nothing fails. |
| Needs a reviewer | Only a person or a review agent can judge it (naming, premature abstraction, honest error messages). |
| Process | Held by the workflow or by a person. |
| Switched off | A person turned its check off in `.coast-eng-standards/config.json`. Nothing enforces it until they turn it back on. |

The installer counts the enforced rules (for example "rules enforced by a check: 24 of 74") and writes the number into your `CLAUDE.md`. The count includes rules that name only enabled machine checks. A warning alone never counts. If only some checks in a group can block a change, the rule counts as partly enforced. The verifier checks references against the shipped configuration and project switches. It does not run the checks or establish which files they cover.

## Guard-rails for AI agents

If you use Claude Code, session hooks stop an agent from editing the check files, changing cloud infrastructure, skipping hooks, force-pushing, ending its turn with commits that are not on the default branch or with failing checks on what it changed, running the whole suite twice on the same commits, and deploying when you did not ask. See [Working with AI coding agents](ai-agents.md).

## Where the checks live

In your project. The installer copies the checks, hooks and rules into it. It records the installed release in `.coast-eng-standards/standards-version`. Nothing needs to be cloned or kept in sync elsewhere. The project moves to each new release on its own at the start of a Claude Code session ([Automatic updates](options.md#automatic-updates)). To upgrade by hand, run the installer with `--release`.

## What it never does

- The checks never send your code anywhere. The CI templates run only where you install them.
- The checks never call an AI model. The one exception is the fixer: when the default branch is red, or the nightly deploy command fails, `nightly.py` starts an agent only when `fixer.command` is configured. Set it to `""` to start none.
- The checks never edit your code. They only refuse. The fixer agent edits code only to make a red default branch pass or a failed nightly deploy finish.
