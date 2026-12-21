# Where the checks run

*Last updated: 2026-12-21*

This page says which checks run at each moment, on which machine, and how long they take. Pick a setup below, then set the keys it names in `.coast-eng-standards/config.json`. Every key and flag is described once, in [Options](options.md).

## Choose tests by behaviour

Start with a failure the change could cause. A test that submits a form twice and checks the database for one write can catch a duplicate charge. Counting calls in a source file misses that behaviour. Keep checks for structural rules, such as a forbidden dependency, in the scanner.

Reuse existing coverage. One test can prove a criterion across several helpers. Introduce a second test when it catches a distinct failure, such as a denied request making a write. Preserve existing coverage when consolidating similar cases.

A module boundary narrows the search for affected tests. A caller can still depend on a permission decision or an error code. See [Protect module APIs](module-contracts.md) for selecting consumer tests and retaining independent evidence.

## The five moments

| Moment | What runs | Which machine | How long |
|---|---|---|---|
| Claude Code ends its turn with session hooks loaded | Format, lint, types and the direct tests of the files the agent changed ([the finish-time check](options.md#the-finish-time-check)) | The machine the agent runs on | Seconds for format and lint. A type check loads every file the changed files import. Stopped after `own_checks.seconds` (600 by default). |
| You commit | The scanner on the lines you added, the commit-message check, and the finish-time check on the staged code files | Yours | Seconds when the session's finish-time check already passed those files. Otherwise the same as the finish-time check. |
| You push to the default branch | With `full_checks.where: push`: every check on what the push changed, build and tests included. With `after-merge`: the quick checks only (below). | The machine that pushes | `push`: the affected build and tests. With `after-merge`, the finish-time check can still run direct tests and the project type check. |
| After the merge | When a runner is configured, it checks the merged revision ([Checks after the merge](options.md#checks-after-the-merge)) | A self-hosted runner, a GitHub-hosted runner, or Xcode Cloud | The project's full build and test suite. `runs.py report` prints the median and worst seconds per check. |
| Each night | Pull the default branch, check it, hand a failure to the fixer agent, deploy when green ([The nightly deploy](options.md#the-nightly-deploy)) | The machine that holds the nightly schedule | Reuses a passing record for this revision. Otherwise runs the checks first. Deployment still takes time. |

A push that updates only work branches runs no check. The default branch is where the checks apply.

Under `full_checks.where: after-merge`, the push to the default branch runs:

- the rules scanner
- the formatter and the linter on the changed files
- the duplicate-code check
- the protected-branch check
- `own-checks`: the finish-time check on changed code unless a cached result covers the files and checkout inputs

The build and the tests print `gate: build — runs after the merge (full_checks.where)` and are left to the run after the merge.

### What actually reaches deployment

`after-merge` changes the push hook. It does not install a runner or schedule a deployment. A scheduled `nightly.py deploy` checks the revision before deploying. Running a raw deploy command directly can miss that check. Confirm the deployment entry point and the revision in the run record.

The wider run can reuse an earlier result. When the same commit has passed, it can skip the checks. With a passing ancestor it selects tests for changes since that ancestor. A changed manifest or an unavailable test graph can require a full run. A passing default test command covers only the suites it includes. Check whether database, integration and browser suites have their own runner.

For a slow merge, separate timings in the checkout’s `coast-eng-standards-gate/last-push.log` and `coast-eng-standards-gate/own-checks.jsonl` under the Git directory from those in `runs.py report`. The latter records wider runs, including nightly checks. A long nightly test step alone cannot establish the duration of a local push.

## Choose a setup

| You have | Web, React Native, Android, Python | iOS, macOS |
|---|---|---|
| A second machine that stays on | `after-merge`, a self-hosted runner, and the nightly schedule on that machine | `after-merge`, Xcode Cloud, and the nightly schedule on that machine |
| Only your own computer | `push`, or `after-merge` with the GitHub-hosted fallback and its monthly cap | `push`, or `after-merge` with Xcode Cloud; the nightly schedule on your computer |

The finish-time check and the commit checks are the same in every setup.

## With a second machine that stays on

1. In `.coast-eng-standards/config.json`, set the whole set to run after the merge. Agents cannot edit this file.

   ```json
   {"full_checks": {"where": "after-merge"}}
   ```

2. Install the CI template:

   ```bash
   python3 <standards>/enforcement/adopt.py <project> --ci
   ```

   This writes `.github/workflows/coast-eng-standards-main-check.yml` on web, React Native, Android and Python.
3. Register the second machine as a self-hosted runner for the repository, with the extra label `coast-eng-standards` (Settings > Actions > Runners > New self-hosted runner).
4. In the workflow, replace the placeholder install step in both jobs with the project's install command, for example `npm ci`.
   - The runner reads its `PATH` from the `.path` file in its folder and other variables from `.env` there. Put the folders of the project's tools (Node, the package manager, the deploy tool) in `.path`. A type check that needs more memory than Node's default gets `NODE_OPTIONS=--max-old-space-size=8192` in `.env`.
   - On macOS, `./svc.sh install` starts the runner in its own security session, which cannot read the login keychain. An agent program that keeps its sign-in there then reports that it is not signed in. Remove the `SessionCreate` key from the runner's file in `~/Library/LaunchAgents`, then unload and load it.
5. Install and sign in the agent program named in `fixer.command` on that machine. The fixer runs there when the default branch is red.
6. Clone the project on that machine into a folder used only for the nightly run. The nightly run refuses a checkout that is not on the default branch, or has changed tracked files.
7. In that clone, print the schedule, then save and load it as the printed comment says:

   ```bash
   python3 .coast-eng-standards/checks/nightly.py schedule --print launchd
   ```

   Use `cron` or `systemd` in place of `launchd` on Linux.
8. Set `deploy.command`, and `notify.command` if you want a message when the default branch stays red or a deploy does not happen.

GitHub does not bill the minutes a self-hosted runner uses.

## With no second machine

### Web, React Native, Android, Python

Choose one:

- **Keep `full_checks.where: push`** (the default). Every check runs inside the push, on your computer, on what the push changed. Nothing runs anywhere else.
- **Use `after-merge` with the GitHub-hosted fallback.** Install the CI template as above. With no self-hosted runner online, the `check` job waits in the queue. Once a day the `fallback` job runs on a GitHub-hosted Linux runner: when the default branch's newest commit has no run record, it cancels the waiting `check` runs and runs the whole set itself.

What the fallback costs:

| Fact | Value |
|---|---|
| Included usage on GitHub Free, personal or organisation | US$12 a month, shared by every private repository of the account. At $0.006 a minute for a Linux 2-core runner, that is about 2,000 minutes. |
| macOS runner | $0.062 a minute, about ten times Linux |
| Public repositories | Standard GitHub-hosted runners are free |
| Rounding | Each job is rounded up to a whole minute. The fallback's first step costs one minute a day even when it stops at once. |
| No payment method on the account | GitHub blocks usage when the included amount is used up. Nothing is charged. |
| The template's own cap | `CAP_MINUTES` in the workflow, 600 by default. The fallback stops once the run records show that many GitHub-hosted minutes this calendar month. |
| One run | At most 20 minutes (`timeout-minutes`) |

Sources: GitHub's [Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions) and [runner pricing](https://docs.github.com/en/billing/reference/actions-runner-pricing) pages.

### The nightly deploy from your own computer

The nightly run works from your own computer, with the same steps 6 to 8 as above. Use a separate clone for it: the nightly run refuses a checkout that is on a work branch or has changed tracked files, and sends `notify.command` "not deployed tonight" with the reason.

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

- **Finish-time checks on one machine run one at a time.** A check waits while another session's check runs. The wait counts against `own_checks.seconds`. When the whole limit passes waiting, the check prints `NOT JUDGED — another run held the machine lock` and the turn ends.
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

The fixer agent, then you.

1. The run after the merge records the failure on the run records branch.
2. `nightly.py fix` hands the failures to the agent in `fixer.command`, up to `fixer.attempts` times (2 by default). The agent is told to fix the cause on the default branch, never weaken a test, run only the failed and related tests, land the fix on the default branch (a push, or on a protected branch a pull request it merges itself once its checks pass), and not deploy. A fix that does not reach the remote counts as a failed attempt; it is never recorded green or deployed.
3. After each attempt, the checks run again on what failed and on what changed. The build and the type check run whole.
4. When it is still red after the last attempt, `notify.command` gets one line.

Every session that starts while the default branch is red on record opens with a line saying so: `The default branch is RED on record: …`. Fix it before other work. The fixer's account must be able to land work on the default branch: push to it, or open and merge a pull request.

### Why didn't tonight's deploy happen?

Read the nightly log, `.git/coast-eng-standards-gate/nightly.log` in the nightly clone. The `notify.command` line, when one was sent, says the reason.

| Reason | What you see |
|---|---|
| The computer was off, or the schedule is not loaded | No line in the log for that night, and no message |
| `deploy.nightly` is `false` | `the nightly deploy is switched off (deploy.nightly)` |
| Nothing merged since the last deploy | `nothing new since the last deploy` |
| The clone is on a work branch, or has changed tracked files | `not deployed tonight: the checkout is on …` or `tracked files have changes` |
| `git pull --ff-only` failed | `not deployed tonight: git pull --ff-only failed (…)` |
| The checks could not run | `not deployed tonight: the checks could not run` |
| Still red after the fixer's attempts | `not deployed tonight: main is red after N fix attempt(s): …` |
| `deploy.command` is blank | `not deployed tonight: deploy.command is blank` |
| The deploy command failed, and still failed after the fixer's attempts | `not deployed tonight: the deploy command exited N after K fix attempt(s)`, with the path of `last-deploy.log` |

### How do I deploy now?

- **Through an agent:** say so in your own message, using one of `deploy.ask_words` (`deploy`, `release`, `ship`, in any form). The `deploy-needs-ask` session hook refuses a deploy command when your latest message has none of them.
- **For testing on your device:** list the server deploy command in `deploy.test_commands`. A session then runs it straight from its work, with no ask and no wait for the checks. See [Deploying for device testing](options.md#deploying-for-device-testing).
- **Yourself:** run the deploy command. The session hooks do not apply to you.
- **Checked first:** in the nightly clone, run `python3 .coast-eng-standards/checks/nightly.py deploy`. It checks the default branch, hands a failure to the fixer, and deploys only when green.

### Will I run out of Xcode Cloud hours or GitHub minutes?

- **Xcode Cloud:** run `xcode_cloud.py hours`. It prints the month-end pace and exits 3 when the month is on pace to pass the 25 free hours. App Store Connect's usage page is the billing figure.
- **GitHub-hosted minutes:** only the fallback job uses them. It stops at `CAP_MINUTES` a month (600 by default), and one run is at most 20 minutes. With no payment method on the account, GitHub blocks usage when the included amount runs out, so nothing is charged. `runs.py report` prints the hours each runner used this month.
- **Self-hosted runner:** free. The cost is the machine's power.
