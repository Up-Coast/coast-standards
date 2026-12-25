# Options

*Last updated: 2026-12-25*

Every setting you can change, and where it lives. The installer creates all of these files in a `.coast-eng-standards/` folder in your project.

| File | What it holds | Section |
|---|---|---|
| `.coast-eng-standards/config.json` | Switches and settings | [Settings file](#settings-file) |
| `.coast-eng-standards/rules-exceptions.json` | Temporary excuses for a check | [Exceptions file](#exceptions-file) |
| `.coast-eng-standards/paths.json` | Which of your files are which | [Paths file](#paths-file) |
| `.coast-eng-standards/rules/` | The installer keeps the numbered rule files and the license here. The task index in the context file lists the local guides. |
| `.coast-eng-standards/xcode-scheme` | The Xcode scheme to build | [Other project files](#other-project-files) |
| `.coast-eng-standards/module-kinds.json` | Which folders and targets are modules, and of what kind | [Other project files](#other-project-files) |
| `.coast-eng-standards/ratchet-baseline.json` | Baseline counts | [Baselines](#baselines) |
| `.coast-eng-standards/standards-version` | The release your project carries | [Versions and releases](#versions-and-releases) |

`.coast-eng-standards/config.json` and `.coast-eng-standards/rules-exceptions.json` define what is enforced. Only the owner approves changes. Claude Code session hooks can block edits. For Codex or a shell, protect these files with project permissions and an [independent comparison](module-contracts.md).

## Upgrade from version 2 or 3

Version 4 reserves `.coast-eng-standards/` for Coast Engineering Standards. Coast is a separate Mac application. Major upgrades require an explicit install.

1. Finish active sessions and pushes. Start from a clean branch with a committed copy of the current installation. From the approved release of Coast Engineering Standards, run `python3 enforcement/adopt.py /path/to/project --dry-run`. Include `--codex` if you want project instructions for both editors. For an older installation this previews the folder migration only.
2. Run the same command without `--dry-run`. The installer moves known state files and files listed in the old manifest. It keeps your config, dates, baselines, module declarations and chosen history branch. It leaves unrelated files in `.coast/`. Resolve competing installations or linked state files before retrying.
3. Review `git diff` and search the project for old paths with `git grep -n -F '.coast/'`. Update your scripts, edited linter exclusions, product integrations and scheduled commands. Regenerate the schedule with `python3 .coast-eng-standards/checks/nightly.py schedule --print launchd` on a Mac and replace the old job. Keep only one job.
4. The default environment prefix is now `COAST_STANDARDS_`. Update custom environment settings, including `COAST_SCOPE` to `COAST_STANDARDS_SCOPE`. Chained pre-push hooks also receive `COAST_GATE=1` for compatibility. New checks and logs use `coast-eng-standards-gate` in Git’s metadata. Old local logs stay in place.
5. If using Actions, replace the old workflow with the new template, retain your settings, review `runs.branch` and register the new runner label. The installer avoids adding a duplicate workflow. Verify the scheduled check on the candidate commit before you rely on it to gate deployment.

## Installer flags

Run the installer as `python3 <release>/enforcement/adopt.py <project> [flags]`. `<project>` is the project's root folder, which must be a git repository. The installer is safe to run again: it changes nothing when nothing changed.

| Flag | What it does |
|---|---|
| `--platform NAME` | Sets the platform: `ios`, `macos`, `android`, `react-native`, `web` or `python`. Default: the platform recorded in `.coast-eng-standards/platform`, or detected from your project files. |
| `--dry-run` | Prints what would change, then measures the project as it is under `Where this project stands`. Writes nothing and starts no build. See [Adopt in an existing project](existing-projects.md). |
| `--init` | Asks the on/off questions again (scanner rules, pre-push steps, session hooks, writing guides) and writes the answers to `.coast-eng-standards/config.json`. A first install at a terminal asks them anyway, once. |
| `--yes` | Takes every default without asking. Everything is on. |
| `--owner NAME` | The builder's name, used in refusal messages ("ask NAME first"). Saved as `owner.name`. |
| `--product NAME` | The product's name. Saved as `owner.product`. |
| `--org NAME` | The organisation's name. Saved as `owner.org`. |
| `--release VERSION` | Downloads that version (for example `1.9.1`, or `latest` for the newest) and installs from it instead of from the copy you ran. Use it to update. |
| `--measure-tools [STEPS]` | Measures the tool baselines again: build warnings, formatter findings, linter findings and a missing test target. A first install does this anyway. Add a list to skip work, for example `--measure-tools format,lint` to measure without building. |
| `--lower-baselines` | Updates the ratchet baseline, measured from the code as it is now. A count that fell is lowered. A count that rose is left and reported. Nothing is installed. Use it when a push is refused because a count went down. An AI agent may run it, because it can only lower counts. It cannot be combined with `--init`, `--measure-tools` or `--secret-scan`, and the project must already be installed. |
| `--codex` | Adds the project instructions for Codex in `AGENTS.md`. The installer refreshes the managed section on subsequent runs. See [Codex setup](ai-agents.md#codex-setup). |
| `--ci` | Also installs the template that runs the whole set of checks after each merge: `.github/workflows/coast-eng-standards-main-check.yml` on web, React Native, Android and Python, or `ci_scripts/ci_post_clone.sh` on iOS and macOS. A copy the project changed is kept. See [Checks after the merge](#checks-after-the-merge). |
| `--secret-scan` | Scans every tracked file for secrets again. A first install always does this. |
| `--by NAME` | The name recorded on new baselines. Default: your git `user.name`. |
| `--checks-dir PATH` | Installs the checks somewhere other than `.coast-eng-standards/checks/`. Use it when that path clashes with an existing folder, for example `--checks-dir scripts/checks` in a project that has `Scripts/`. Saved under `layout` in the config and used on every later run. |
| `--jscpd-bin PATH` | The `jscpd` program to use. Default: the `JSCPD_BIN` environment variable, then your `PATH`, then `npx --no-install`. |
| `-h`, `--help` | Prints the list of flags. |

## Settings file

`.coast-eng-standards/config.json` holds the switches and settings. The installer writes it on the first install, from your answers or from the defaults. It never rewrites your answers.

Edit the file by hand. The next commit, push or agent action reads it. You do not need to re-run the installer. Any key you leave out keeps its default. A list you write replaces the default list.

Everything is on by default. The defaults look like this:

```json
{
  "version": 1,
  "owner": {"name": "", "product": "", "org": ""},
  "rules": {"off": [], "severity": {}, "retired_words": []},
  "seats": {"off": []},
  "session_hooks": {"off": []},
  "linters": {"off": []},
  "writing_guides": {"off": []},
  "auto_update": true,
  "ratchet_days": 90,
  "full_checks": {"where": "push"},
  "own_checks": {"off": [], "seconds": 600},
  "deploy": {"command": "", "nightly": true, "time": "02:30", "ask_words": ["deploy", "release", "ship"], "test_commands": []},
  "versioning": {"scheme": "semver", "custom": ""},
  "fixer": {"command": "", "attempts": 2},
  "notify": {"command": ""},
  "runs": {"branch": "coast-eng-standards-runs"},
  "xcode_cloud": {"issuer_id": "", "key_id": "", "key_file": ""},
  "layout": {}
}
```

An example with some changes:

```json
{
  "version": 1,
  "owner": {"name": "Pat Lee", "product": "Example App", "org": ""},
  "rules": {
    "off": ["scrim-modal"],
    "severity": {"inline-comment": "advisory"},
    "retired_words": ["synergy"]
  },
  "seats": {"off": ["gh-ruleset"]},
  "ratchet_days": 120
}
```

### All keys

| Key | Type | Default | What it does |
|---|---|---|---|
| `version` | number | `1` | The format of the file. Leave it as it is. |
| `owner.name` | text | `""` | The builder's name in refusal messages and the `CLAUDE.md` block. Blank reads as "the builder". |
| `owner.product` | text | `""` | The product's name. Blank reads as "this project". |
| `owner.org` | text | `""` | The organisation's name. |
| `rules.off` | list of ids | `[]` | Scanner rules that do not run. Use the id from a `FAIL` line (`:scrim-modal:`). |
| `rules.severity` | object of id → level | `{}` | Lowers a scanner rule's level, including built-in checks. Levels, highest first: `block` (refuses), `ratchet` (a baseline count that may only go down), `advisory` (reported, never refuses). You can only lower a level. A setting that raises one is refused with an error. |
| `rules.retired_words` | list of words | `[]` | Extra words the retired-wording check refuses, on top of the shipped list. |
| `seats.off` | list of names | `[]` | Steps of the pre-push hook that do not run. The push prints `gate: <name> OFF (config)`. Names are in the table below. |
| `session_hooks.off` | list of names | `[]` | AI agent guard-rails that do not run. Names are in the table below. |
| `linters.off` | list of names | `[]` | Linters and formatters the pre-push hook skips. The installer adds no config file for them. Names are in the table below. |
| `writing_guides.off` | list of names | `[]` | Writing guides the installer does not add to `.claude/skills/`. Names are in the table below. Switch them off if your project already has its own documentation instructions. |
| `auto_update` | `true` or `false` | `true` | Keeps the project on the newest release of its major version. Claude Code checks at startup and commits updates locally on a clean branch. A new major version is never installed this way. Set `false` to stay on the installed release until a person runs the installer. See [Automatic updates](#automatic-updates). |
| `ratchet_days` | whole number, 1 or more | `90` | Days from today to the deadline the installer writes on a new baseline. |
| `full_checks.where` | `"push"` or `"after-merge"` | `"push"` | Where the whole set of checks runs. `push`: inside the push to the default branch, on the machine that pushes. `after-merge`: somewhere else, after the merge (see [Checks after the merge](#checks-after-the-merge)); the push then runs only the quick checks. |
| `own_checks.off` | list of names | `[]` | Pieces of the finish-time check that do not run: `format`, `lint`, `types`, `tests`. See [The finish-time check](#the-finish-time-check). |
| `own_checks.seconds` | whole number, 1 or more | `600` | The time limit on the tests of one finish-time check. Format, lint and the build are not counted. Tests that pass the limit are stopped and reported as not judged. |
| `deploy.command` | text | `""` | The command that deploys the project, for example `npm run deploy`. Blank means the nightly run checks but does not deploy. A session may run this command only when the builder's latest message asks for a deploy. |
| `deploy.nightly` | `true` or `false` | `true` | Whether the nightly run deploys after its checks pass. `false` switches the nightly deploy off. |
| `deploy.time` | 24-hour time | `"02:30"` | When the nightly run starts, in the time zone of the machine that runs it. |
| `deploy.ask_words` | list of words | `["deploy", "release", "ship"]` | The verbs or phrases the Claude Code hook recognizes in a direct deployment request. |
| `deploy.test_commands` | list of commands | `[]` | Deploy commands a session may run without being asked, for example `["firebase deploy --only functions"]`. The full command must match, including all arguments. For a product that is not live, has no test server and cannot show new work on the builder's device until the server has it. The session runs it straight from its work, before the push checks. Empty the list when the product is live or a test server exists. See [Deploying for device testing](#deploying-for-device-testing). |
| `versioning.scheme` | `semver`, `calver` or `custom` | `"semver"` | How an agent decides a release's version from what changed since the last one. `semver` is the convention in `rules/07-documentation-git-process.md`: 0.x for betas, 1.0 for the first public launch, minor for new functionality, patch for bug fixes only, major for something significant. `calver` builds the version from the release date. `custom` uses the text in `versioning.custom`. |
| `versioning.custom` | text | `""` | Your own version scheme, in a sentence or two, for example `major.week.build, as in 1.26.2 for week 2 of 2026`. Required when `versioning.scheme` is `custom`, and an agent follows it instead of the default. With `calver` it may describe the form of the date. |
| `fixer.command` | text | `""` | The agent command a failing default branch, or a nightly deploy that failed, is handed to. The failures are appended as its last argument. Blank means no agent is started. Review the configured agent’s permissions and billing before enabling it. Upgrades keep an existing command. |
| `fixer.attempts` | whole number, 0 or more | `2` | How many times the agent may try before the builder is told. A failed nightly deploy gets the same number of attempts, counted separately. |
| `notify.command` | text | `""` | A command run with one line of text as its last argument when the default branch stays red or a nightly deploy did not happen. Blank means nobody is told. |
| `runs.branch` | branch name | `"coast-eng-standards-runs"` | The branch the run records are kept on. See [Run records](#run-records). |
| `xcode_cloud.issuer_id` | text | `""` | The issuer id of the App Store Connect API key that `xcode_cloud.py hours` reads the team's Xcode Cloud hours with. `ASC_ISSUER_ID` overrides it. |
| `xcode_cloud.key_id` | text | `""` | That key's id. `ASC_KEY_ID` overrides it. |
| `xcode_cloud.key_file` | path | `""` | The path of the key's `.p8` file, kept outside every repository. `~` is expanded. `ASC_KEY_FILE` overrides it. |
| `layout` | object | `{}` | Moves the installed files (see [Layout keys](#layout-keys)). |

A rule whose every check is switched off is counted as **switched off**, never as enforced. The count in the `CLAUDE.md` block reads, for example, "24 of 74 (3 switched off)". Use a switch for something that does not apply to your project. Use the [exceptions file](#exceptions-file) to set something aside for a while.

### Pre-push steps (`seats.off`)

| Name | What the step does |
|---|---|
| `build` | Builds the project with warnings treated as errors. |
| `tests` | Runs the platform's test runner. |
| `lint` | Runs the platform's linter with the shipped config. |
| `format` | Runs the formatter in check mode. |
| `rules-scan` | Runs the rules scanner on what the push adds, and on the whole project. |
| `doc-comments` | Counts missing doc comments across the project. Reports only. |
| `jscpd` | Refuses new duplicated code. |
| `own-checks` | Runs format, lint, types and the related tests on the files the push changed, unless a finish-time check already passed on the same content. Runs only when `full_checks.where` is `after-merge`. |
| `gh-ruleset` | Reads the GitHub ruleset for the default branch. Requires a pull request, protection against deletion and force-pushes, and an empty bypass list. The repository chooses its approval count and any hosted checks. |

### Session hooks (`session_hooks.off`)

| Name | What it does |
|---|---|
| `governing-edit` | Refuses an agent's edit to a file that defines the checks. |
| `chained-cd` | Refuses a `cd X && …` chain. Use one command with absolute paths instead. |
| `infra-command` | Refuses infrastructure commands, except their read-only forms. |
| `no-verify` | Refuses `--no-verify` and every other way around the git hooks. |
| `force-push` | Refuses a force push. |
| `scan-at-commit` | Scans the staged changes before an agent commits. |
| `scan-on-edit` | Scans a file after an agent edits it. |
| `unpushed-at-stop` | Refuses to end an agent's turn with commits that are not on the remote's default branch (a pushed work branch does not count). |
| `own-checks-at-stop` | Refuses to end an agent's turn while format, lint, types or the related tests fail on the files the agent changed. |
| `full-run-once` | Refuses a second whole test run or whole type check on commits that already had one. |
| `deploy-needs-ask` | Refuses a deploy command unless the builder's latest message asks for a deploy. An exact command in `deploy.test_commands` passes. |
| `rules-at-start` | Checks for same-major updates when `auto_update` is on, then prints the rules and the enforced count when a session starts. Switching it off also stops automatic updates. |

### Linters (`linters.off`)

| Platform | Names |
|---|---|
| iOS, macOS | `swiftlint`, `swiftformat` |
| Android | `detekt`, `ktlint`, `androidlint` |
| React Native, web | `eslint`, `tsc`, `prettier` |
| Python | `ruff`, `mypy` |

### Writing guides (`writing_guides.off`)

Writing guides are Claude Code skills that an AI agent follows when it writes documentation. The installer adds each one that is on to `.claude/skills/<name>/SKILL.md`, and the `CLAUDE.md` block tells agents to use them. They are guidance, not checks: nothing refuses a commit because of them.

| Name | What it covers |
|---|---|
| `write-developer-documentation` | READMEs, quickstarts, settings and CLI references, troubleshooting pages, design documents, rule documents, changelogs and release notes. |
| `write-a-guide` | Short guides to a tool, dashboard or process, for the people who use or look after it. |

A guide is yours to edit once installed. The installer updates it only while it still matches the shipped version. When you switch a guide off, the installer removes it on its next run, unless you have edited it.

### Layout keys

Set these under `layout` only when your project must move the installed files.

| Key | Default |
|---|---|
| `checks_dir` | `.coast-eng-standards/checks` |
| `hooks_dir` | `.githooks` |
| `session_hook` | `.coast-eng-standards/hooks/claude-hook.py` |
| `settings_file` | `.claude/settings.json` |
| `rules_document` | `docs/domain-rules.md` |
| `ai_rules_document` | `docs/ai-features-rules.md` |
| `context_file` | `CLAUDE.md` |
| `skills_dir` | `.claude/skills` |
| `lock_name` | `coast-eng-standards-push.lock` |
| `temp_prefix` | `coast-eng-standards-` |
| `env_prefix` | `COAST_STANDARDS_` |

The `.coast-eng-standards` folder itself cannot move. The hooks find the settings file through it, so `layout.state_dir` is refused.

## Exceptions file

`.coast-eng-standards/rules-exceptions.json` sets something aside for a while. It has two kinds of entry, and both can sit in the same list.

### Skip a pre-push step until a date

Use it when a step is wrong for your situation and you are waiting on a fix.

```json
{
  "exceptions": [
    {"seat": "build", "reason": "the build needs env vars this checkout has not got",
     "who": "Pat Lee", "when": "2026-09-16", "until": "2026-09-30"}
  ]
}
```

| Field | Meaning |
|---|---|
| `seat` | The step to skip: `build`, `tests`, `lint`, `format`, `rules-scan`, `doc-comments`, `jscpd`, `gh-ruleset` or `own-checks`. `format`, `lint`, `tests` and `build` also skip that piece of the finish-time check (`build` skips `types`). `full-run-once` lets a whole test run or whole type check through the `full-run-once` session hook. |
| `reason` | Why. Printed on every push. |
| `who` | Who excused it. Printed on every push. |
| `when` | The date you wrote the entry. |
| `until` | Required. The last day the step is skipped, as `YYYY-MM-DD`. After it, the step runs again. An entry with no `until` is ignored, so a skip cannot become permanent. |

### Excuse one scanner rule on one file

Use it for a test fixture that looks like a secret, a scaffold file that looks like a second theme file, or a false positive you have reported.

```json
{
  "exceptions": [
    {"id": "secret-literal", "path": "Tests/Auth/FixtureKeys.swift",
     "reason": "a fake key read by the code under test",
     "who": "Pat Lee", "when": "2026-09-16"}
  ]
}
```

| Field | Meaning |
|---|---|
| `id` | The scanner rule id from the `FAIL` line. |
| `path` | An exact file, or a folder ending in `/**`. |
| `reason`, `who`, `when` | Why, who, and the date written. |

## Paths file

`.coast-eng-standards/paths.json` tells the scanner which of your files are which. The installer writes a first version when it finds your theme file. If you move that file, run the installer again: it records the new location and leaves the rest of the file as you wrote it. Edit it if your project is laid out differently from your platform's default.

```json
{
  "platforms": {
    "ios": {
      "classes": {
        "theme": ["MyApp/DesignSystem/Theme.swift"],
        "ui_lib": ["MyApp/DesignSystem/**"],
        "plans": ["plans/**", "docs/handoff/**"]
      }
    }
  }
}
```

The classes you will set most often:

| Class | Meaning |
|---|---|
| `theme` | The one file where colours, fonts and spacing live. |
| `ui_lib` | Your shared components. |
| `ui` | Screens and views. The scanner looks for bare user-facing text here. |
| `strings` | Your translation files. |
| `tests` | Test code. |
| `plans` | Planning documents, transcripts, and anything else that is not product code. |
| `config_home` | Where hostnames and environment settings are allowed. |

## Other project files

| File | What it does |
|---|---|
| `.coast-eng-standards/rules/` | The installer keeps the numbered rule files and the license here. The task index in the context file lists the local guides. |
| `.coast-eng-standards/xcode-scheme` | For an Xcode project: the scheme name to build and test. Without it, the first scheme Xcode lists is used. |
| `.coast-eng-standards/module-kinds.json` | Names a module's kind when the module check's conventions get it wrong: `app` (the composition root), `module`, `interface` or `shared`. An entry with a `/` or `*` is a folder pattern (`src/modules/*`, one module per folder); any other entry is a name (a Swift target, a Gradle module, a Python package). Example: `{"version": 2, "app": ["MyApp"], "module": ["src/modules/*"], "interface": ["JournalInterface"], "shared": ["DesignKit"]}`. The installer rewrites an older file (`feature` instead of `module`) in this shape. See [What gets checked](what-gets-checked.md#modules). |
| Linter and formatter configs | `.swiftlint.yml`, `eslint.config.mjs`, `detekt.yml`, `ruff.toml` and so on. The installer adds one only if you have none. They are yours to edit. The installer does not touch a file you changed. |
| `.claude/skills/write-developer-documentation/`, `.claude/skills/write-a-guide/` | The writing guides. Yours to edit. See [Writing guides](#writing-guides-writing_guidesoff). |
| `docs/domain-rules.md` | Your project's copy of the rules. It is yours to edit. Its first line names the release its text comes from. The installer never replaces a copy from the same release. When a newer release changes the rules, the installer replaces your copy, and keeps it as `docs/domain-rules.v<release>.md` if you had edited it. |

### Declare module roots on web and React Native

A person edits `.coast-eng-standards/module-kinds.json`. Use folder paths or patterns for these platforms. A pattern such as `src/lib/*` matches each immediate child folder. Declare only folders you intend to treat as separate modules.

```json
{
  "version": 2,
  "module": ["src/lib/invoices", "src/lib/payments"],
  "shared": ["src/adapters/storage"]
}
```

Explicit entries override name conventions. For example, putting `src/modules/*` under `module` also classifies `src/modules/core` as a feature. Use [the module inventory](what-gets-checked.md#check-which-files-the-module-check-sees) to confirm each root, kind and public entry.

### Swift storage ownership

For iOS and macOS, a project owner can add `"storage": ["Records"]` to the existing `.coast-eng-standards/module-kinds.json` object. Use exact target names. Keep the existing module classifications. A project with one database owner lists only that target. An empty list prohibits detected storage access everywhere. Omit the field to retain UI and API checks without restricting other targets.

The list adds a restriction. It never permits direct access in a UI target or exposure of raw handles. Confirm each listed target exists and owns the named responsibility. Do not add a failing caller to silence the check. The scanner recognizes common frameworks and operations and cannot prove every storage path.

## Baselines

A baseline is a count of problems the project already had when it installed the standards. The count may only go down. Each count has a deadline, after which the check blocks.

| File | What it holds |
|---|---|
| `.coast-eng-standards/ratchet-baseline.json` | Scanner counts and tool counts (build warnings, linter and formatter findings, a missing test target). Each has a date, a deadline and, for tools, a per-file map. |

- Do not edit the counts by hand.
- To lower a count that fell, run the installer with `--lower-baselines` (or run a normal install again).
- To move a deadline, a person edits the file and records who and why under `moves`. Raising a count or moving a deadline is always a person's decision.

### Scanner counts for built-in checks

When a project sets a built-in check to `ratchet`, the full tree scan counts its findings on each full run. This includes checks that normally run on added lines. A missing baseline allows zero findings. The installer uses the same counts when it records baselines. An advisory prints the diagnosis and allows the change.

## Versions and releases

`.coast-eng-standards/standards-version` records the release installed in your project. It takes one of two forms:

- `1.2.0`: installed from a published release.
- `1.2.0+<commit>`: installed from a checkout that was not at a release tag.

The installer's last line prints the same value. To change release, run the installer with `--release`.

The newest release is the version in `CHECKS-VERSION` on the standards repository's `main` branch. Every merge to `main` raises it. A release downloads from its tag, `v<version>`. When the tag is not published yet, it downloads from `main`, but only when `main` holds that same version.

### Automatic updates

With `auto_update` on (the default), every Claude Code session start does this before it prints the rules:

1. Reads the newest version. The answer is reused for 5 minutes, so several sessions starting together ask once.
2. Compares it with `.coast-eng-standards/standards-version`. When the project is on the newest release, nothing else happens.
3. Checks the remote's default branch. If it already has the newest release, nothing is installed here. Follow the agreed integration plan and leave pinned reviews at their assigned revision.
4. When the newest release is a new major version (`3.0.0` for a project on `2.9.0`), nothing is installed. The session is told the major exists and follows the release the project carries. A major version changes what a project must do, so it is adopted on purpose, per project: read its changelog, then run the installer with `--release <version>`.
5. Defers if the checkout has staged, unstaged or untracked changes, no commit or a detached HEAD. Otherwise it downloads the release and runs the installer. It checks the branch, commit and changed files against the installer’s report before staging. Unexpected changes stop the automatic commit. Review any files left behind. A successful update makes one local commit on the current branch. Nothing is pushed.
6. Tells the session what changed: the changelog sections between the two releases, and what the new or changed checks find in the existing code (findings, files and folders).
7. Tells the session to apply the rules within the authorized task. Unrelated findings are reported once and left alone. Only assigned migrations call for sizing the fixes in story points. Small mechanical changes in one area (3 or less) can proceed within scope. Larger changes (5 or more) need approval for the migration scope. Existing approval counts.

These safeguards take effect after installing the updated hooks. On an older release, use a clean checkout for the upgrade. A failed check or download never stops the session. It prints one line naming the release the session follows.

To update without a Claude Code session, run the updater by hand from the project:

```bash
python3 .coast-eng-standards/checks/self_update.py
```

To stay on one release, set `"auto_update": false` in `.coast-eng-standards/config.json`. Only a person can change this file, so an agent cannot switch updates off.

| Environment variable | What it does |
|---|---|
| `COAST_STANDARDS_CACHE` | The folder releases are downloaded into. Default: `$XDG_CACHE_HOME/coast-standards` when that variable is set, else `~/.cache/coast-standards`. |
| `COAST_STANDARDS_RELEASES` | The address release tarballs are downloaded from, for a mirror. |
| `COAST_STANDARDS_MAIN_ARCHIVE` | The address of the tarball of `main`, used when a version's tag is not published yet. |
| `COAST_STANDARDS_VERSION_URL` | The address of `main`'s `CHECKS-VERSION`, read to find the newest version. |
| `JSCPD_BIN` | The `jscpd` program to use. |

## Project reference

[Document a project](project-documentation.md) covers `project_docs.py`, local storage and the optional documentation coverage check. The reference uses the installation’s platform and module declarations. Nothing is published automatically.

## The finish-time check

When Claude Code ends its turn, the `own-checks-at-stop` session hook checks the files that agent changed in this session. It runs the formatter, the linter, the type checker and the changed files' own tests. While any of them fails, the agent cannot end its turn, and it is shown the failures.

Codex and other editors can run `python3 .coast-eng-standards/checks/own_checks.py --worktree` from the project. It checks current changes against HEAD and untracked code, including other people’s edits in the same checkout. It exits 0 when the checks passed, 1 when a check failed and 2 when nothing was judged.

The cache matches each checked file by path and content in one checkout. It also watches file names, sizes, modes, modification times and package-manager metadata. Staging or committing unchanged files can reuse the check. A change elsewhere in the checkout can invalidate it. Environment or service changes may be invisible to this cache. The deployment checks still apply.

The `pre-commit` hook runs the same check on the staged code files, because Claude Code loads the session hooks only when it is opened in the project's folder and git runs its hooks wherever the session was opened. Files the session's check already passed, unchanged, are not checked again. A staged file with changes that are not staged is refused. `own-checks` in `seats.off` switches off the commit run and the push step.

A check that reaches no verdict is `NOT JUDGED`. It is never a pass and is never cached.

| Where | A failed check | Not judged |
|---|---|---|
| The end of a Claude Code turn | The turn cannot end (exit 2) | The turn ends. The reason and the command that judges the files are printed. |
| `own_checks.py --staged` (the commit) | Refused, exit 1 | Refused, exit 2, `FAIL pre-commit own-checks:0:not-judged: <reason>` |
| `own_checks.py --range` (the push under `after-merge`) | Refused, exit 1 | Refused, exit 2 |
| `own_checks.py --worktree` | Exit 1 | Exit 2 |

The causes are a time limit, a busy machine lock, an interrupted run, a missing hook, selected tests that ran nothing, a piece that could not run what it selected, and a run that ended before every piece reported. [The commit was refused: NOT JUDGED](where-the-checks-run.md#the-commit-was-refused-not-judged) lists the fix for each. `own_checks.py --status` prints the last result and, for a result that was not judged, the reason and the command.

When the checks cannot tell which tests a change reaches, the tests piece runs the whole suite and prints the reason: a Swift package or Gradle project whose module graph gave no selection, an Xcode project whose project file or scheme does not prove the mapping, a web project whose test script is not Jest or Vitest, a Python change the import graph does not cover.

| Platform | Format | Lint | Types | Tests |
|---|---|---|---|---|
| Web, React Native | `prettier --check` on the files | `eslint --max-warnings 0` on the files | `tsc --noEmit --incremental` on the project, with its own build-info file | the test files the agent changed, and the test file named after each changed file |
| Swift package | `swift-format lint` on the files | `swiftlint` on the files | `swift build` (incremental) | `swift build --build-tests`, then `swift test --skip-build --filter` for the test targets that depend on the changed targets |
| Xcode project | `swift-format lint` on the files | `swiftlint` on the files | `xcodebuild build` (incremental, for this Mac's processor only) | `xcodebuild build-for-testing`, then `xcodebuild test-without-building`, with `-only-testing:` for the test targets that depend on the changed targets ([Xcode projects](#xcode-projects)) |
| Android | `ktlint` on the files | not run | not run (the test task compiles) | `gradlew :<module>:test` for the affected modules |
| Python | `ruff format --check` on the files | `ruff check` on the files | `mypy` on the files | the test files whose imports reach the changed files |

- The check can reuse a pass for matching paths, contents and checkout inputs.
- Checks from several sessions on one machine run one at a time.
- Tests that have not finished after `own_checks.seconds` are stopped, and the check is reported as not judged. The turn ends, and a commit of those files is refused until they are judged.
- The build is not counted against the limit. For an Xcode project and a Swift package the tests are built first and the clock starts when they run. For the other platforms it starts with the test command, which may compile first.
- At the end of a turn the whole check, its build included, is stopped after 14 minutes, because Claude Code stops a hook after 15. A commit has no such limit.
- Switch off one piece with `own_checks.off`, or the whole check with `session_hooks.off`.

What it costs on an 8-core laptop with 24 GB, measured on a Next.js project of 5,800 TypeScript files: format 1 s and lint 23 s for two files. A type check loads every file the changed files import, so checking four files loaded 2,776 files (46 s, 3 GB of memory); the whole project took 83 s and 4.4 GB. The incremental type check re-reads only what changed since its last run. The test step runs a file's own tests and not every test that imports it: for a file imported across the project, "related tests" was 5,455 tests and 11 minutes.

## Test selection

A local check that selects direct Jest or Vitest files and receives a standard no-tests message reports `NOT JUDGED`. It leaves the result out of the pass cache and refuses the commit. In the full checker, an empty related search is skipped. A whole suite or retry reporting zero tests fails. See [No selected tests ran](where-the-checks-run.md#no-selected-tests-ran) for how to verify separately configured suites.

A selected `swift test` or `xcodebuild test` run passes only when the run reports at least one test. The count comes from the `swift test` output, or from the `xcodebuild` result bundle read with `xcrun xcresulttool`. The hook prints `tests: <n> test(s) ran (<runner>)`.

| The run exited 0 and | At a commit or the end of a turn | In a push or a full run |
|---|---|---|
| the selected tests ran nothing, or the count cannot be read | `NOT JUDGED`; the commit is refused | `FAIL tests: …`; refused |
| the whole suite ran nothing | fails | fails |
| the whole suite ran and the count cannot be read | passes, with `tests: NOT CONFIRMED` | passes, with `tests: NOT CONFIRMED` |

### Xcode projects

The build and the test selection are separate. The build is always the scheme's own build. The tests are selected from what the project declares (`xcode_graph.py`):

- A file belongs to the targets whose build phases list it, or whose synchronized folders contain it.
- A target depends on the targets in its target dependencies, the targets whose products it links, its host application, its UI-test target application, and the targets whose module its Swift files import.
- The selection is the test targets among the changed files' targets and every target that depends on them, limited to the test targets the scheme's test action or default test plan runs.
- When every changed file is a test file that declares its own `XCTestCase` classes, the selection is those classes (`-only-testing:<Target>/<Class>`). Otherwise it is whole test targets (`-only-testing:<Target>`).

A file's name selects nothing. `WidgetTests.swift` runs for a change to `Widget.swift` only when its test target depends on the target that owns `Widget.swift`.

The hook prints the selection and its reason on a `gate: tests —` line at a commit, in a push and in a full run. The whole scheme runs, with the reason, when:

| The change or the project | Printed reason starts |
|---|---|
| A changed file that no target lists | `<path> is listed in no target of the project` |
| A file inside a local Swift package | `<path> is inside the local Swift package <folder>` |
| A project file, scheme, test plan, `.xcconfig`, `Info.plist`, entitlements file, `project.yml`, `Package.swift` or a dependency lockfile | `<path> is project configuration that any target can depend on` |
| No `.xcodeproj` in the checkout, or one that cannot be read | `no .xcodeproj with a project.pbxproj was found`, `<file> could not be read` |
| The scheme has no file in the checkout, or its test plan cannot be read | `the scheme <name> has no .xcscheme file`, `the test plan <file> could not be read` |
| Two projects that define the same target name | `two projects define a target named <name>` |
| A change to the checks or the linter configuration | the scope's own reason |

`gate: tests SKIPPED — no test target run by <scheme> depends on what changed` means the project proves that no test covers the change. A `gate: tests — note:` line names each test target that depends on the change and is missing from the scheme.

Set up an existing Xcode app:

1. Write the scheme name to `.coast-eng-standards/xcode-scheme`.
2. Share that scheme: in Xcode, Product, Scheme, Manage Schemes, tick **Shared**, and commit it. The file is `<project>.xcodeproj/xcshareddata/xcschemes/<scheme>.xcscheme`. A generated project writes it from the scheme its definition declares.
3. Add every test target to the scheme's Test action, or to its default test plan.
4. Give each test target what it tests: a host application for unit tests, a target application for UI tests, or a target dependency on the framework.
5. Read what the checks see. This changes no file:

   ```sh
   python3 .coast-eng-standards/checks/xcode_graph.py describe --scheme <scheme>
   ```

The output lists each target, its kind and its dependencies, the test targets the scheme runs, the test targets it leaves out, and the code targets no test target depends on.

- A project that generates its `.xcodeproj` (XcodeGen, Tuist) is read from the generated project in the checkout, committed or not. Define the scheme and its test targets in the generator's own file, and generate the project before a commit. A change to `project.yml` runs the whole scheme. A checkout with no generated project has nothing to read, so the whole scheme is asked for.
- A change inside a local Swift package runs the whole scheme. The project file does not record which targets a package's sources reach.

### Choose the simulator

An iOS project's tests run on one simulator. The hook prints it before every test run, at a commit, in a push and in a full run:

```text
tests: destination — iPhone 17 (iOS 26.0, id=<UDID>), chosen by the environment variable COAST_STANDARDS_XCODE_DESTINATION
```

With no choice, the hook takes the compatible iPhone simulator with the newest runtime, then the greatest name, then the greatest id. That is the same device on every run of one machine. An iPad-only app gets an iPad.

To choose the simulator yourself, set one of these. The first one set wins.

| Where | Lasts | Command |
|---|---|---|
| The environment variable `COAST_STANDARDS_XCODE_DESTINATION` | One command, or one shell | `COAST_STANDARDS_XCODE_DESTINATION='name=iPhone 17' git commit` |
| The clone's own git setting `coast-eng-standards.xcode-destination` | Every commit, push and finish-time check in this clone | `git config --local coast-eng-standards.xcode-destination 'name=iPhone 17'` |

The git setting lives in `.git/config`, which is never committed. A simulator's id belongs to one machine, so `config.json` has no key for it. The variable's prefix and the setting's section follow the layout keys `env_prefix` and `temp_prefix`.

The value names one simulator:

| Value | Means |
|---|---|
| `id=<UDID>`, or the UDID alone | That simulator |
| `name=iPhone 17`, or the name alone | The available simulator with exactly that name |
| `name=iPhone 16,OS=18.2` | The one with that name on that runtime, when the name exists on several |
| `platform=iOS Simulator,name=iPhone 16,OS=18.2` | The same; `xcodebuild`'s own form is accepted |

List what can be chosen. This changes nothing:

```sh
python3 .coast-eng-standards/checks/xcode_destination.py list --scheme <scheme>
```

A choice is refused, with the simulators that would work, when:

- no available simulator has that id or name;
- the name fits more than one compatible simulator;
- the simulator runs another system, is on a runtime older than the app's deployment target, or is a device family the app is not built for;
- the simulator list cannot be read.

A refused choice fails the tests with `FAIL tests xcode-destination:0:not-usable: …`. The tests do not run on another simulator or on the Mac.

- **Deployment target and device family** are read from `IPHONEOS_DEPLOYMENT_TARGET` and `TARGETED_DEVICE_FAMILY` when the project file writes them as plain values. When a build setting file sets them, the printed line says the deployment target was not read, and `xcodebuild` judges the runtime.
- **No compatible simulator, and no choice:** the tests run on the Mac (Designed for iPad), and the line says so.
- **A macOS project** always tests on the Mac. A set choice is reported as not used.
- **One test run per simulator at a time.** A test run holds a lock named after the simulator's id in the system temp folder. A second project that chose the same simulator waits and prints `tests: waiting for the simulator …`. Different simulators run together. A lock left by a run that died is broken.
- The hook reads the simulator list. It never boots, shuts down, erases or deletes a simulator. `xcodebuild` boots the chosen simulator when it is not running.
- The lock covers test runs these hooks start. It does not see a simulator another session is using by hand. When the automatic choice is already booted, the printed line says so. Give each session its own simulator with the variable.

## Project formatting

Full Prettier checks on web and React Native projects use the project's usual settings and ignore files. They exclude the installed standards directory, checks, platform rule documents, the two writing guides and instruction files containing an installer block. Prettier handles whole files, so review any project notes alongside those blocks separately. Regular project documentation, unmanaged instructions, application code and tests still follow your project settings. The installer leaves your `.prettierignore` alone.

## Checks after the merge

Set `full_checks.where` to `after-merge` to move the whole set of checks out of the push. [Where the checks run](where-the-checks-run.md) walks through the setups. The push to the default branch then runs the quick checks only: the rules scanner, the formatter and the linter on the changed files, the duplicate-code check, and the protected-branch check. It also runs `own-checks` on changed files that no finish-time check has already passed.

The following options can run the configured checks after a merge. Choosing `after-merge` alone does not install or schedule a runner.

| Platform | Where | Cost |
|---|---|---|
| Web, React Native, Python, Android | A GitHub Actions self-hosted runner on a machine the builder owns, from `enforcement/ci/main-check.yml` | Free. GitHub does not bill self-hosted runner minutes. |
| Any supported platform | A clean local checkout running `nightly.py verify` by hand before a deploy, or `nightly.py check --runner local` from a schedule you install | Uses your machine. No hosted minutes. |
| iOS, macOS | Xcode Cloud, with `enforcement/ci/ci_post_clone.sh` as `ci_scripts/ci_post_clone.sh` | 25 compute hours a month come with Apple Developer Program membership. 100 hours a month cost US$49.99. Hours used are in App Store Connect, Users and Access, Xcode Cloud. |

Xcode Cloud runs custom scripts and installs tools with Homebrew, and a script that exits with a nonzero code fails the build. `ci_post_clone.sh` runs the formatter, the linter, the rules scanner and the duplicate-code check there. The build and the tests are the Xcode Cloud workflow's own Build and Test actions.

With none of these set up, nothing checks a merged commit. The push says so in its `gate: PENDING` lines, and a session start shows `Full checks are PENDING on the default branch` until a passing run is on record for that exact commit. `nightly.py verify` is the command for that case: [What actually reaches deployment](where-the-checks-run.md#what-actually-reaches-deployment).

| Command | What it does |
|---|---|
| `nightly.py verify [--runner TEXT]` | Verifies the clean checkout of the remote default branch's exact commit and prints `VERIFIED <commit>`. Never pulls, never deploys. Exit 0 verified, 1 a check failed, 2 nothing could be judged. |
| `nightly.py pending` | One line when `full_checks.where` is `after-merge` and the default branch's commit has no passing full run on record. Nothing otherwise. |
| `nightly.py red [--pending]` | One line when the default branch is red on record. With `--pending`, the pending line too. The session start uses this. |

Prices from GitHub's [Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions) and [runner pricing](https://docs.github.com/en/billing/reference/actions-runner-pricing) pages and Apple's [Xcode Cloud](https://developer.apple.com/xcode-cloud/) page.

### When the default branch is red

1. `nightly.py check` records the failure.
2. Only with a configured command, `nightly.py fix` hands the failures to the agent in `fixer.command`, up to `fixer.attempts` times. The agent fixes the cause and lands it on the default branch: a push, or a pull request it merges itself when the branch is protected. A fix that does not reach the remote counts as a failed attempt.
3. Each attempt is checked again, running only what failed and the tests related to what changed.
4. If the branch is still red after the last attempt, `notify.command` gets one line.

### The whole set runs once

`full_check.py run` runs the whole set once per set of commits. After it:

- The first verification after upgrading from a release before 4.4.1 runs the configured checks in full. Older timing records remain available. They cannot establish that the checkout was clean throughout verification.
- A commit that passed under the revised checks can reuse that result. A refused check or a command reporting no completed checks cannot supply a pass.
- After a red run, each check that failed runs again on the whole project, because checking only the files changed since cannot prove it fixed. Failed jest or vitest tests are the exception: only those test files run again, with the tests the changes since reach. Tests of other runners record no file names, so they run whole.
- The checks that passed run only on the files changed since, and not at all when the commit is the same.
- A session that starts a whole test run or a whole type check on commits that already had one is refused by the `full-run-once` session hook. The refusal names the command that runs only the failed and related tests.

## The nightly deploy

`nightly.py deploy` is the nightly run. Nothing starts it until you install a schedule for it on a machine that holds the project; `deploy.time` is the time that schedule uses. Each run does this:

1. Use a clean checkout of the default branch. Pull it and confirm the local commit matches the fetched revision. A local commit ahead of the remote stops the run.
2. Verify the commit. Changes to tracked files, new non-ignored files or a change of commit during the checks invalidate the run.
3. After a failure, use the fixer only if the owner configured one, as in [When the default branch is red](#when-the-default-branch-is-red). A failed pull or a refusal to verify stops the attempt.
4. Recheck the branch, working tree and commit immediately before running `deploy.command`. With a remote, confirm that it still points at the verified commit. If the branch advanced, check the new revision on the next run.
5. If the deploy command fails and a fixer is configured, hand it the failure and the end of the command's output. The agent finds the cause and fixes it, in the project or in what the deploy depends on. Then the run starts again from step 1, so a fix that changed the default branch is checked before it is deployed. This happens up to `fixer.attempts` times.
6. When it cannot reach green, or the deploy still fails after the fixer's attempts, do not deploy, and send one line to `notify.command`.

Use one isolated checkout per runner. Keep ignored build output separate from product inputs. Deploy an immutable artifact from the checked revision. A shell command that fetches a different revision or builds from a shared directory can defeat the comparison. Keep release credentials and [independent contract verification](module-contracts.md) outside the candidate’s control.

Print a schedule for it with `nightly.py schedule --print launchd`, `cron` or `systemd`. Switch the nightly deploy off with `"nightly": false` under `deploy`.

Ask directly in a short message such as “Please deploy it now.” The Claude Code hook uses `deploy.ask_words` to recognize a request. “Is it deployed?”, a negation, an example in a code block or a conditional instruction cannot stand in for a request. When in doubt, give the command separately. The agent must verify the intended project, destination and authorization. The hook cannot infer every target or detect every possible shell command.

The hook keeps a session decision for the current deployment settings. It clears the decision at the next message. Older releases may have kept prompt text in `coast-eng-standards-gate/asks/` inside the Git directory. The new hook ignores those files and leaves them for private review.

### Deploying for device testing

Some products cannot show new work on the builder's device until the server side is deployed. While the product is not live and has no test server, list that deploy command in `deploy.test_commands`:

```json
"deploy": {"test_commands": ["firebase deploy --only functions"]}
```

Only the full listed command qualifies for device testing. Adding `--project app`, changing the arguments or prefixing an environment assignment loses the exception. Put the intended destination in the approved command and verify the active account. A local-only assignment still excludes deployment. Run the complete checks on the agreed schedule.

When the product goes live or a test server exists, set `test_commands` to `[]`. Deploys then go to the test server first, then to production.

## Run records

Every run of the whole set of checks and every nightly deploy appends one line to `runs.jsonl` on the branch named by `runs.branch`. The branch holds only that file, so a record never starts a check.

Print the first-try pass rate, the failed checks and the median and worst seconds per check for the last 10 runs, then the hours per runner this month with the month-end pace:

```bash
python3 .coast-eng-standards/checks/runs.py report --last 10
```

| Field | What it holds |
|---|---|
| `project` | The project's name |
| `kind` | `main-check`, `nightly-deploy` or `local` |
| `sha`, `since` | The commit checked, and the earlier checked commit it built on |
| `first_try` | `true` when every check passed on the first run for that commit |
| `failed`, `failed_tests` | The checks and the test files that failed |
| `seconds` | Seconds per check |
| `runner`, `date` | Where and when it ran |
| `checkout_verified` | The runner checked that the source tree stayed on the same clean commit at verification boundaries. Check `failed` for the outcome. Older runs and deployment-only records lack this field. |
| `deployed`, `fix_attempts` | Whether the nightly run deployed, and how many fixes it took |

The finish-time check keeps its own log in `<git common dir>/coast-eng-standards-gate/own-checks.jsonl`, one line per run, shared by every worktree of the repository.

## Run every check on one push

A push normally runs only the checks for what it changed ([how it works](how-it-works.md)). To run every check once, for example before a release or in CI:

```bash
COAST_STANDARDS_SCOPE=all git push
```

A scoped push judges tool counts by the per-file map in `.coast-eng-standards/ratchet-baseline.json`. The installer writes that map with `--measure-tools`. Until it exists, the build, linter and formatter steps run on the whole project and say so.
