# Where the checks run

*Last updated: 2026-12-24*

This page says which checks run at each moment, on which machine, and how long they take. Pick a setup below, then set the keys it names in `.coast-eng-standards/config.json`. Every key and flag is described once, in [Options](options.md).

## Choose tests by behaviour

Start with a failure the change could cause. A test that submits a form twice and checks the database for one write can catch a duplicate charge. Counting calls in a source file misses that behaviour. Keep checks for structural rules, such as a forbidden dependency, in the scanner.

Reuse existing coverage. One test can prove a criterion across several helpers. Introduce a second test when it catches a distinct failure, such as a denied request making a write. Preserve existing coverage when consolidating similar cases.

A module boundary narrows the search for affected tests. A caller can still depend on a permission decision or an error code. See [Protect module APIs](module-contracts.md) for selecting consumer tests and retaining independent evidence.

## The five moments

| Moment | What runs | Which machine | How long |
|---|---|---|---|
| Claude Code ends its turn with session hooks loaded | Format, lint, types and the direct tests of the files the agent changed ([the finish-time check](options.md#the-finish-time-check)) | The machine the agent runs on | Seconds for format and lint. A type check loads every file the changed files import. The tests are stopped after `own_checks.seconds` (600 by default); the build is not counted. |
| You commit | The scanner on the lines you added, the commit-message check, and the finish-time check on the staged code files | Yours | Seconds when the session's finish-time check already passed those files. Otherwise the same as the finish-time check. A check that reaches no verdict refuses the commit ([NOT JUDGED](#the-commit-was-refused-not-judged)). |
| You push to the default branch | With `full_checks.where: push`: every check on what the push changed, build and tests included. With `after-merge`: the quick checks only (below). | The machine that pushes | `push`: the affected build and tests. With `after-merge`, the finish-time check can still run direct tests and the project type check. |
| After the merge | When a runner is configured, it checks the merged revision ([Checks after the merge](options.md#checks-after-the-merge)) | A local checkout, a self-hosted runner, or Xcode Cloud | The configured checks, including any reused results. `runs.py report` prints the median and worst seconds per check. |
| Each night | Pull the default branch, check it, report failures, optionally invoke a configured fixer, deploy when green ([The nightly deploy](options.md#the-nightly-deploy)) | The machine that holds the nightly schedule | Reuses a passing record for this revision. Otherwise runs the checks first. Deployment still takes time. |

A push that updates only work branches runs no check. The default branch is where the checks apply.

Under `full_checks.where: after-merge`, the push to the default branch runs:

- the rules scanner
- the formatter and the linter on the changed files
- the duplicate-code check
- the protected-branch check
- `own-checks`: the finish-time check on changed code unless a cached result covers the files and checkout inputs

The build and the tests print `gate: build — NOT RUN in this push (full_checks.where is after-merge); pending until a full run`. The push ends with two `gate: PENDING` lines: what did not run, and the command that runs it. Nothing in the push schedules that run.

### What actually reaches deployment

`after-merge` changes the push hook. It does not install a runner or schedule a deployment. A scheduled `nightly.py deploy` checks the revision before deploying. Running a raw deploy command directly can miss that check. Confirm the deployment entry point and the revision in the run record.

A pending check never authorizes a deploy. With no runner and no schedule, verify the commit by hand before you deploy it:

```sh
python3 .coast-eng-standards/checks/nightly.py verify
```

Run it in a clean checkout of the default branch. It needs no scheduler and no hosted runner, and it never pulls and never deploys.

1. It refuses a work branch, uncommitted changes, untracked files, and a commit that is not the remote default branch's exact commit. The refusal names the `git pull --ff-only` command.
2. It runs the checks the run records do not already prove for this commit. A passing record for the same commit is reused. A failed record repeats what failed. A record with no completed checks proves nothing, so everything runs.
3. It confirms the checkout and the remote still hold the same commit.
4. It prints `verify: VERIFIED <full commit>` and the deploy command on record.

| Exit | Meaning | What to do |
|---|---|---|
| 0 | `VERIFIED`: every check passed on this exact commit | Deploy that commit and no other |
| 1 | `NOT VERIFIED`: a check failed, or the checks reported no result | Fix the cause, land it on the default branch, run `verify` again |
| 2 | Nothing could be judged: the checkout is not ready, or the commit moved during the checks | Do what the line names, run `verify` again |

A session start under `after-merge` shows one line while the default branch's commit has no passing full run on record: `Full checks are PENDING on the default branch at <commit> …`, with the same command. `python3 .coast-eng-standards/checks/nightly.py pending` prints that line on request. The line states what is on record. It does not say a runner will check the commit, because the checks cannot know that one exists.

The wider run can reuse an earlier result. When the same commit has passed, it can skip the checks. With a passing ancestor it selects tests for changes since that ancestor. A changed manifest or an unavailable test graph can require a full run. A passing default test command covers only the suites it includes. Check whether database, integration and browser suites have their own runner.

For a slow merge, separate timings in the checkout’s `coast-eng-standards-gate/last-push.log` and `coast-eng-standards-gate/own-checks.jsonl` under the Git directory from those in `runs.py report`. The latter records wider runs, including nightly checks. A long nightly test step alone cannot establish the duration of a local push.

## Choose a setup

The default is local. All supported platforms can use the Git hooks on a developer machine. You can keep a second checkout on an always-on Mac or Linux machine with the project’s toolchain. Apple builds require macOS. Neither local setup requires a GitHub Actions runner, Claude SDK, model API key or automatic fixer.

### Local checks before release

1. Start with the default `full_checks.where` of `push` until the release checks are working. Keep the installer’s `--ci` flag off for a local setup.
2. Use a dedicated, clean clone of the project. Update the default branch, install dependencies and verify the revision. Run the following from its root.

   ```sh
   git pull --ff-only
   python3 .coast-eng-standards/checks/nightly.py verify
   ```

   `verify` prints the full commit it verified. [What actually reaches deployment](#what-actually-reaches-deployment) lists its exit codes.

3. Verify an expected failure prevents the candidate from releasing in a disposable rehearsal. Check that required integration tests, migrations, consumer contracts and production builds actually ran. Check the revision again before releasing. Keep credentials separate from untrusted code.
4. Once the scheduled job or release process can enforce this, the owner can set `full_checks.where` to `after-merge` in `.coast-eng-standards/config.json`. Local commits and default-branch pushes keep their focused checks. Check the runner’s record for the exact release commit.
5. Leave `fixer.command` empty to have failures reported without starting an AI agent. Upgrading preserves existing choices. Review the saved command before scheduling. A local process may use a subscription or a metered API depending on the tool and its authentication.

### Optional self-hosted GitHub Actions

Only use `adopt.py <project> --ci` if you want workflow files. On web, React Native, Android and Python the template targets the self-hosted runner label `coast-eng-standards`. Set up that runner, choose the correct default branch and replace the dependency step with your install command before enabling it. A queue remains pending if the runner is off. The template has no daily hosted fallback and starts no model.

An existing workflow belongs to the project. Review previous versions for scheduled runs, `ubuntu-latest` fallbacks and automatic fixer steps. Reinstalling the standards leaves edited workflows in place. Standard hosted runners are free in public repositories. For private repositories check [GitHub billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions) before opting into any hosted service.

### The nightly deploy from your own computer

For an approved automated deploy, set `deploy.command` and optionally `notify.command` in the dedicated clone’s configuration. Preview the schedule with `python3 .coast-eng-standards/checks/nightly.py schedule --print launchd`. Use `cron` or `systemd` on Linux. Review the printed command and use the scheduler’s installation instructions. Printing a schedule does not start it.

For a check without deployment, schedule the local check above in a checkout that updates dependencies for the target revision. The deploy command pulls the branch itself. A custom release outside this command must enforce its own checks.

When the computer is not running at `deploy.time`:

| Scheduler | Asleep | Switched off |
|---|---|---|
| launchd (macOS) | The run starts when the Mac wakes. Several missed nights become one run. | That night's run does not happen. |
| cron | Skipped | Skipped |
| systemd timer, as printed | Not covered here | `Persistent=true` starts the missed run at the next boot. |

A run that never started tells nobody: `notify.command` is sent only by a run that started. Nothing is lost. The next run deploys everything merged since the last deploy, after checking it.

## Apple apps: Xcode Cloud

On iOS and macOS, the whole set runs on Xcode Cloud after the merge.

1. Install the script:

   ```bash
   python3 <standards>/enforcement/adopt.py <project> --ci
   ```

   This writes `ci_scripts/ci_post_clone.sh`. Xcode Cloud runs it after it clones the repository. It runs the linter, the formatter, the rules scanner and the duplicate-code check, and a failure fails the build.
2. In the Xcode Cloud workflow, add the Build and Test actions. The script does not build or test.

Xcode Cloud cannot write to the records branch itself. Run `python3 .coast-eng-standards/checks/xcode_cloud.py record` on a schedule (the nightly job can run it first): it adds each finished Xcode Cloud build of a commit in this repository as a run record under the runner `xcode-cloud`, once. A nightly run then finds the commit already checked and does not run the whole set again. Without it, the nightly run checks the commit again on your Mac.

The Apple Developer Program membership includes 25 Xcode Cloud compute hours a month, shared by every app of the team. 100 hours a month cost US$49.99 ([Apple's Xcode Cloud page](https://developer.apple.com/xcode-cloud/)).

Watch the hours three ways:

| Where | What it shows |
|---|---|
| App Store Connect, Users and Access, Xcode Cloud | The hours Apple bills. This is the figure that counts. |
| `python3 .coast-eng-standards/checks/xcode_cloud.py record` | Adds this repository's finished Xcode Cloud builds (not pull-request, canceled or skipped builds) to the run records, once each. Same API key as `hours`. |
| `python3 .coast-eng-standards/checks/xcode_cloud.py hours` | The team's hours this month per product, the total, and the month-end pace against the 25 free hours. Exits 3 when the month is on pace to pass them, so a scheduled job can send a notice. Needs an App Store Connect API key (`xcode_cloud.*` in [the settings](options.md#all-keys), or `ASC_ISSUER_ID`, `ASC_KEY_ID`, `ASC_KEY_FILE`). |
| `python3 .coast-eng-standards/checks/runs.py report` | Hours per runner this month, from the run records, with the month-end pace. A runner named `xcode-cloud` is compared with the 25 free hours. Xcode Cloud builds appear here once `xcode_cloud.py record` has added them. |

`xcode_cloud.py` counts the time from each build run's start to its finish. App Store Connect may count compute hours differently, so read its page before you buy hours.

## FAQ

### The commit was refused: NOT JUDGED

**Means:** the finish-time check had something to judge and reached no verdict. That is never a pass and is never cached. The commit (and under `after-merge` the push) is refused with `FAIL pre-commit own-checks:0:not-judged: <reason>`, exit 2, and the command that judges the files again.

| Reason printed | Cause | What to do |
|---|---|---|
| `the tests did not finish in N s` | The tests passed the time limit. The run was stopped. | Run the printed command. If the tests need longer, the owner raises `own_checks.seconds`. |
| `the checks did not finish in N s, the longest a turn's end may take` | The build and the tests together took longer than a turn's end may. | Run the printed command. It limits only the tests, and it reuses what is already built. |
| `another run (pid N) held the machine lock` | Another session's check ran for the whole limit. | Wait for it, then run the printed command. |
| `the run was stopped (SIGTERM)` or `a signal stopped the checks` | The check was interrupted. Its processes were stopped and the lock released. | Run the printed command. |
| `no pre-push hook was found` | The checks are not installed in this checkout. | Run the installer on the project. |
| `no selected tests ran` | Tests were selected and the runner ran none of them. | See [No selected tests ran](#no-selected-tests-ran). |
| `tests: <reason>` | A piece could not run what it selected, for example a project with test files and no test script. | Do what the reason names. |
| `the checks ended without a result for …` | The run ended before every piece reported. | Run the printed command and read its whole output. |

The printed command is one of:

```sh
python3 .coast-eng-standards/checks/own_checks.py --staged     # what the commit checks
python3 .coast-eng-standards/checks/own_checks.py --worktree   # every changed code file, staged or not
```

Each exits 0 when the checks passed, 1 when a check failed and 2 when nothing was judged.

When Claude Code ends a turn, the same result prints `NOT JUDGED` with the command and lets the turn end. An interrupted or slow session stays usable. The commit of those files is what refuses.

A skip with a proven reason is a pass, not a gap: no test file belongs to the change, no test target depends on what changed, a piece is in `own_checks.off`, or a dated exception excuses the seat.

### No selected tests ran

A direct check can name an integration test that the default Jest or Vitest configuration excludes. When the runner prints its standard no-tests message, the hook prints `gate-no-tests`. The finish-time check reports `NOT JUDGED`, caches nothing and refuses the commit.

Fix it one of two ways:

- Make the runner include the test: check the include and exclude patterns of the project's test command.
- When another suite owns that test, the owner records it: a dated `tests` entry in `.coast-eng-standards/rules-exceptions.json`, or `tests` in `own_checks.off`. Run the owning suite yourself.

A normal related-test search can legitimately find no tests. Look for `gate-no-tests` in the log. A whole suite or retry must run tests. Check the selection, include and exclude patterns and the command used by the project. Run database or browser tests through their configured suites. Check the individual results when some cases could be skipped. A custom reporter can hide the standard message. Use [independent verification](module-contracts.md) for required cases.

### The push, or the finish-time check, takes too long

Measure one normal push first. This shows elapsed seconds and the outcome for each command and for the whole hook. A named `--seat` run replaces this log too.

```bash
grep '^push-time ' "$(git rev-parse --absolute-git-dir)/coast-eng-standards-gate/last-push.log"
```

- A long `lock` means the push waited for another push. A long `project-hook` means the project’s previous hook did the work. Make sure it respects `COAST_STANDARDS_GATE=1` when it would otherwise repeat a check.
- For `own-checks`, inspect `own-checks.jsonl` in the common Git directory's `coast-eng-standards-gate/` folder. A finish-time check can still type-check the project and run direct tests under `after-merge`.
- For `build` or `tests`, check `full_checks.where` and the scope reported in the log. Set up and prove a runner before choosing `after-merge`. See [Choose a setup](#choose-a-setup).
- A nightly run is a different measurement. Use `python3 .coast-eng-standards/checks/runs.py report --last 10` and compare the same stage on similar changes. Trace slow test files and repeated setup before changing coverage or time limits.

The total includes startup and work outside the timed commands. It excludes the network transfer after the hook and the time a review takes. A timeout leaves an unverified result.

Two waits are normal:

- **Finish-time checks on one machine run one at a time.** A check waits while another session's check runs. The wait has a clock of its own, as long as `own_checks.seconds`, and takes nothing from the tests' time. When it runs out, the check prints `NOT JUDGED — another run held the machine lock` and the turn ends. A commit of those files is refused until they are judged.
- **Pushes from one checkout run one at a time.** A second push waits for the first, for up to 45 minutes.

A second whole test run or whole type check is refused by the `full-run-once` session hook. Once the whole suite has run on a commit, it does not run whole again on that commit or any commit that contains it, pass or fail. The refusal names what to run instead: the test files that failed, and the tests related to the files changed since. Under `after-merge`, once the run records branch exists, a whole run belongs to the runner after the merge and is refused in every session.

### My agent was not stopped by the finish-time check, or the session hooks did not run

**Means:** Claude Code was opened somewhere other than the project's own folder. Claude Code reads the project's `.claude/settings.json`, hooks included, "from the session's primary working directory" ([Claude Code settings](https://code.claude.com/docs/en/settings)). A session opened in a parent folder, or in another project, runs none of this project's session hooks.

**How to tell:** the session's start has no line `Coast Engineering Standards — what this session is held to:`.

**What still holds:**

- The git hooks (`pre-commit`, `pre-push`) run wherever the session was opened, when `core.hooksPath` is set in that clone. Check it with `git config core.hooksPath`. The installer sets it.
- The `pre-commit` hook runs the finish-time check on the staged code files, so a commit with failing format, lint, types or direct tests is refused even when the session hooks did not load. A file with changes that are not staged is refused too: stage them or set them aside.
- Under `after-merge`, the push's `own-checks` step runs the finish-time check on what the push changed, unless a finish-time check already passed that exact content.
- Under `push`, the push runs every check on what it changed.

**What to do:**

1. Close the session.
2. Open Claude Code in the project's own folder.

### The default branch is red. Who fixes it?

The person responsible for the change. A fixer agent is optional and off in new installations.

1. The run after the merge records the failure on the run records branch.
2. With an explicitly configured fixer, `nightly.py fix` hands the failures to the agent in `fixer.command`, up to `fixer.attempts` times (2 by default). The agent is told to fix the cause on the default branch, never weaken a test, run only the failed and related tests, land the fix on the default branch (a push, or on a protected branch a pull request it merges itself once its checks pass), and not deploy. A fix that does not reach the remote counts as a failed attempt; it is never recorded green or deployed.
3. After each attempt, the checks run again on what failed and on what changed. The build and the type check run whole.
4. When it is still red after the last attempt, `notify.command` gets one line.

If the default branch is red on record, the session reports the failure at startup. Fix it only when the assignment covers that work. A separately configured nightly fixer needs permission to land changes on the default branch through the project's integration workflow.

### Why didn't tonight's deploy happen?

Use a dedicated checkout. Check for new files with `git status --short` and move generated output outside the source tree. The runner checks the commit and working tree before and after verification and again before deployment. It checks the remote default branch before deploying. A failed check, missing results or a refused attempt must never be treated as success. The first verification after an upgrade from a release before 4.4.1 runs the full configured suite once.

Read the nightly log, `.git/coast-eng-standards-gate/nightly.log` in the nightly clone. The `notify.command` line, when one was sent, says the reason.

| Reason | What you see |
|---|---|
| The computer was off, or the schedule is not loaded | No line in the log for that night, and no message |
| `deploy.nightly` is `false` | `the nightly deploy is switched off (deploy.nightly)` |
| Nothing merged since the last deploy | `nothing new since the last deploy` |
| The local commit is ahead, or the remote changed during checks | `the checkout does not match the remote's default branch` or `cannot confirm the verified commit at the remote default branch` |
| The clone is on a work branch, has changed tracked files or has non-ignored untracked files | `not deployed tonight: the checkout is on …` or `tracked files have changes` |
| `git pull --ff-only` failed | `not deployed tonight: git pull --ff-only failed (…)` |
| The checks could not run | `not deployed tonight: the checks could not run` |
| Still red after the fixer's attempts | `not deployed tonight: main is red after N fix attempt(s): …` |
| `deploy.command` is blank | `not deployed tonight: deploy.command is blank` |
| The deploy command failed, and still failed after the fixer's attempts | `not deployed tonight: the deploy command exited N after K fix attempt(s)`, with the path of `last-deploy.log` |

### How do I deploy now?

- **Through an agent** give a direct instruction such as “Please deploy to staging.” Asking whether a release is deployed gives no permission. Confirm the target. See [Deployment settings](options.md#the-nightly-deploy).
- **For testing on your device:** list the server deploy command in `deploy.test_commands`. A session then runs it straight from its work, with no ask and no wait for the checks. See [Deploying for device testing](options.md#deploying-for-device-testing).
- **Manual release.** Use one of the checked paths below. Running a raw deploy command can bypass the verification step.
- **Checked by hand, with no schedule and no runner:** in a clean checkout of the default branch, run `python3 .coast-eng-standards/checks/nightly.py verify`. Deploy only the commit it prints after `VERIFIED`.
- **Checked first:** in the nightly clone, run `python3 .coast-eng-standards/checks/nightly.py deploy`. It checks the default branch, reports a failure or invokes the configured fixer, and deploys only when green.

### Will I run out of Xcode Cloud hours or GitHub minutes?

- **Xcode Cloud:** run `xcode_cloud.py hours`. It prints the month-end pace and exits 3 when the month is on pace to pass the 25 free hours. App Store Connect's usage page is the billing figure.
- **GitHub-hosted minutes** are unnecessary for the local setup and the current self-hosted template. Check older workflow files for a separate scheduled fallback.
- **Self-hosted runner:** free. The cost is the machine's power.
