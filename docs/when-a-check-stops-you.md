# When a check stops you

*Last updated: 2026-12-24*

## Reading a refusal

Every refusal prints one line:

```
FAIL rules Sources/Home/HomeView.swift:42:ui-string-literal: bare user-facing text in a view — add it to the strings catalog [L-1]
```

From left to right:

| Part | Example |
|---|---|
| The check | `rules` |
| File and line | `Sources/Home/HomeView.swift:42` |
| Short name of the problem | `ui-string-literal` |
| What is wrong and how to fix it | `bare user-facing text in a view — add it to the strings catalog` |
| Rule id in your `docs/domain-rules.md` | `[L-1]` |

Below, `.coast-eng-standards/` is your project's checks folder and `<standards>` is your copy of the standards.

## A line of code was refused

**Means:** the check found exactly what the message says.

1. Fix the line as the message says (move the text to the strings file, use the theme colour, remove the secret).
2. Commit or push again.

## "A count went up"

**Means:** you added a new case of an existing problem that has a baseline (a count that may only go down). Examples: a spacing number in a view, a log line with personal data.

1. Remove the new case, or fix an old one elsewhere so the total does not rise.
2. Push again.

## "A count went down" and the push is still refused

**Means:** you fixed some existing problems. The recorded baseline must come down too, so the count cannot creep back up.

1. Lower the baseline:

   ```bash
   python3 <standards>/enforcement/adopt.py <project> --lower-baselines
   ```

   This only rewrites `.coast-eng-standards/ratchet-baseline.json`. It only lowers counts and never moves a deadline. An AI agent may run it itself.
2. Commit the updated baseline file together with your change.
3. Push again.

Build warnings, linter findings, formatter findings and duplicate code do not refuse when they fall. The hook prints a note suggesting the same command.

## "gate: REFUSED. What failed:"

**Means:** a pre-push check refused the push. The lines under it are the failures the hook found in its output, and the last line names the file that holds the whole output (`.git/coast-eng-standards-gate/last-push.log`, or the worktree's own git dir).

1. Read the failure lines. Open the log for the full context; do not run the whole suite again to find them.
2. Fix what failed.
3. Push again. If tests failed, the retry runs only those test files and the tests your new changes reach, as long as nobody pushed to the default branch in between.

## "own-checks-at-stop: … failed" when an agent ends its turn

**Means:** the agent changed files in this session, and the formatter, linter, type checker or those files' own tests fail on them. The agent cannot end its turn until they pass. The refusal lists the failing pieces, the failure lines and the path of the whole output.

1. Fix what failed.
2. End the turn again. Unchanged files get the same answer without running again.
3. If something cannot be fixed, say plainly which and why. Claude Code ends the turn by itself after eight refusals in a row with no tool call between them.

`own-checks-at-stop: NOT JUDGED` does not hold the turn, and it is not a pass. The check reached no verdict: its tests did not finish within `own_checks.seconds`, the whole check took longer than a turn's end may, it waited that long for another session's check, was interrupted, or ran none of the tests it selected. The turn ends and the line names the command that judges the files.

## "FAIL pre-commit own-checks:0:not-judged: …"

**Means:** the finish-time check on the staged files reached no verdict, so the commit is refused (exit 2). Nothing was cached as a pass.

1. Read the reason on the line.
2. Run the command the refusal prints, for example `python3 .coast-eng-standards/checks/own_checks.py --staged`.
3. Commit again once it passes.

[The commit was refused: NOT JUDGED](where-the-checks-run.md#the-commit-was-refused-not-judged) lists each reason and its fix. The push under `after-merge` prints the same refusal as `FAIL pre-push own-checks:0:not-judged: …`.

## "FAIL own-checks …: the … piece failed on what this push changed"

**Means:** `full_checks.where` is `after-merge`, and the push ran the finish-time check on changed files no finish-time check had passed. One piece failed.

1. Fix what failed.
2. Push again.

## "full-run-once: a whole test run is already on record"

**Means:** the whole test suite, or the whole type check, already ran on this commit or one it contains. It does not run whole again, whether it passed or failed. Under `after-merge`, once the run records branch exists, every whole run belongs to the runner after the merge.

1. Run what the refusal names instead: the test files that failed, and the tests related to the files changed since.
2. For types, end the turn: the finish-time check type-checks what this session changed.

A person can let one through until a date with a `full-run-once` entry in `.coast-eng-standards/rules-exceptions.json`.

## "deploy-needs-ask: nothing is deployed unless the builder asks"

**Means:** an agent tried a deploy command, and your latest message did not ask for a deploy. A deploy command is `deploy.command`, a package script named `deploy…`, `release…` or `publish…`, or a known deploy tool such as `vercel --prod` or `firebase deploy`.

1. Leave the work on the agreed branch. Report what was committed, pushed or deployed. A refusal gives no permission to merge.
2. For an authorized deployment, give a short direct instruction such as “Please deploy to staging.” Device testing can use an [exact listed command](options.md#deploying-for-device-testing) within the assigned scope. Scheduled deployments require a configured runner.

## "The build failed on a warning"

**Means:** the build treats warnings as errors.

1. Fix the warning.
2. Push again.

If the project had warnings at install, they are in the baseline. Only new ones refuse.

## "Another push is running"

**Means:** pushes from the same checkout run one at a time so their builds do not collide.

1. Wait. The hook waits for the other push, then continues.
2. If it gives up after 45 minutes, check that the other push is still running, then push again.

A lock left by a push that died is removed automatically once it is an hour old. The message names the lock folder if you want to remove it yourself.

## "FAIL tests: the selected tests ran nothing"

**Means:** a selected `swift test` or `xcodebuild test` run exited 0 and reported no test, or its count could not be read. A selection that ran nothing proves nothing, so the push or full run is refused. At a commit the same case is `NOT JUDGED`.

1. Read the `gate: tests —` line above it. It names the selected test targets and why.
2. For an Xcode project, run `python3 .coast-eng-standards/checks/xcode_graph.py describe --scheme <scheme>` and check that the scheme's Test action or test plan runs those targets.
3. Check that the selected test classes still exist and are not all skipped or disabled.
4. Run the selection by hand with the `-only-testing:` or `--filter` arguments the log shows.

## "gate: tests — the whole scheme: …"

**Means:** the Xcode project does not prove which tests the change reaches, so every test of the scheme runs. Nothing is refused. The words after the colon say what is missing.

1. To narrow later runs, follow [Xcode projects](options.md#xcode-projects): share the scheme, add the file to a target, give the test target a dependency.

## "No iOS simulator matched"

**Means:** no simulator was chosen, and Xcode found no simulator that can run the app. The tests run on the Mac instead. The `tests: destination —` line says which device was tried.

1. To test on a simulator, install an iOS runtime that matches your app's deployment target.
2. To see the simulators the project can use: `python3 .coast-eng-standards/checks/xcode_destination.py list --scheme <scheme>`.

## "FAIL tests xcode-destination:0:not-usable"

**Means:** you chose a simulator for this machine, and the tests cannot run on it. The message says why: no simulator has that id or name, the name fits several, or the simulator cannot run the app. The tests did not run on any other device.

1. Read the list under the message. Each line is a simulator the project can use.
2. Choose one by its id, or by `name=<device name>,OS=<version>`: [Choose the simulator](options.md#choose-the-simulator).
3. To return to the automatic choice, unset `COAST_STANDARDS_XCODE_DESTINATION` and run `git config --unset coast-eng-standards.xcode-destination`.

## "jscpd is not installed"

1. Install it:

   ```bash
   npm install -g jscpd@5.1.2
   ```

2. Run the installer again so it records your duplicate-code baseline.

## "A file I need to edit is refused"

**Means:** the file defines the checks, and AI agents are not allowed to edit it. These files are: `.coast-eng-standards/` (checks, session hook, config, baselines), `.githooks/`, the rules file, the linter config, and `.claude/settings.json`.

1. If you are a person, edit it yourself.
2. If you are an agent, say what change is needed and why, then stop.

## The check is wrong

1. **Set it aside with an end date.** A person adds an entry to `.coast-eng-standards/rules-exceptions.json`. It can excuse one rule on one file, or one whole pre-push check until a date. Each entry records who and why. See [Options](options.md#exceptions-file).
2. **Report it.** Open an issue on the standards repository with the FAIL line and the refused code.

Do not use `git push --no-verify`. It turns off every check at once and leaves no record. AI agents are blocked from using it.
