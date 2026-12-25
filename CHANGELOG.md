# Changelog

What changes for a project that upgrades, one section per version. Every merge to `main` is a new version: the number is in `CHECKS-VERSION`, and each version is the git tag `v<version>` and a GitHub release with this section as its notes. How to write an entry: [Every merge raises the version](enforcement/DEVELOPER-GUIDE.md#121-every-merge-raises-the-version).

## Unreleased

## 4.11.1 — 2026-12-25

Resolve Swift extension types across targets before treating a storage module as UI.

### Fixed

- **Swift extensions now resolve types across project targets.** A storage target can add a database conformance to a plain value such as `GapCard` declared in another target. The check still blocks database access in UI targets and uses name hints for unresolved extensions.

### Upgrading

Run `adopt.py <project>` again. No configuration changes are required.

## 4.11.0 — 2026-12-25

Check Swift storage boundaries by target and take responsibility for existing test failures.

### Changed

- Swift storage checks group files by target, so a non-UI record extension no longer trips the screen check and a helper in a screen target cannot hide database access. Projects can restrict storage to explicitly named targets in `module-kinds.json`.
- Module rules require a closed implementation and verification of the public API from a consumer. Swift checks flag common database handles and aliases exposed across the boundary.
- Agents must diagnose, repair and verify failed project checks within their authority even when the failure predates the change. Explicit exclusions still apply.

### Upgrading

Run the installer again. Review the target membership and storage ownership guidance before the preflight. Keep the original test and compare any older failure against the default branch when useful.

## 4.10.1 — 2026-12-24

Build a Swift package's tests before the finish-time limit starts.

### Changed

- **`own_checks.seconds` no longer counts compiling a Swift package's tests.** The finish-time check ran `swift test`, which compiled the test targets after the clock had started. It now runs `swift build --build-tests`, starts the clock, then runs `swift test --skip-build`. A test target that does not compile still fails the check. The push and the full run are unchanged.

### Upgrading

- Re-run `adopt.py <project>`. No other changes are needed.

## 4.10.0 — 2026-12-24

Count only the tests against the finish-time limit, and stop recompiling an Xcode app's unchanged code.

### Changed

- **`own_checks.seconds` limits the tests, not the build.** A commit of an Xcode app could be refused as not judged because compiling took most of the limit. The clock now starts when the tests start. The wait for another session's check has a clock of its own. At the end of a turn the whole check still stops before Claude Code's own limit on the hook.

### Fixed

- **The finish-time check no longer recompiles an Xcode app's unchanged code.** Its build compiled for every processor and its tests for one, and each discarded the other's work. Both now build for this Mac's processor. The push and the full run still build for all of them.

## 4.9.1 — 2026-12-23

Say when a changed file is judged whole in the installer preview, and leave no bytecode beside the checks.

### Fixed

- **The installer preview no longer says every existing line waits until it is edited.** A rule that the whole-tree scan also reports, such as a screen that reads storage, is judged on every line of a file a commit changes. The `rules, existing code` row now names those rules and says a commit that changes such a file is refused.
- **A check run by hand leaves no `__pycache__` beside the checks.** `check_rules.py --preflight` wrote one, and `nightly.py verify` then refused the checkout for its untracked files. `check_rules.py`, `check_doc_comments.py`, `import_matrix.py`, `scope.py` and `config.py` now switch bytecode off, as the other checks do.

### Upgrading

- If a project has an untracked `.coast-eng-standards/checks/__pycache__` folder, delete it.

## 4.9.0 — 2026-12-23

Refuse checks that were not judged, verify a commit locally before a deploy, select Xcode tests from the project, choose the simulator, and measure an existing project before adopting.

### Added

- **`nightly.py verify` checks a commit before a deploy, by hand.** It needs no scheduler and no hosted runner. It refuses a work branch, uncommitted or untracked files, and a checkout that is not the remote default branch's exact commit. It reuses a passing record for the same commit, confirms the commit did not move during the checks, and prints `VERIFIED <commit>`. It never pulls and never deploys.
- **Pending full checks are shown with their command.** Under `full_checks.where: after-merge`, the push ends with `gate: PENDING` lines, and a session start shows one line while the default branch's commit has no passing full run on record. `nightly.py pending` prints that line.
- **`xcode_graph.py describe [--scheme <name>]` prints what an Xcode project proves about its tests:** each target, its dependencies, the test targets the scheme runs and the ones it leaves out. It changes no file.
- The hook prints how many tests a `swift test` or `xcodebuild test` run executed.
- **The installer preview measures an existing project.** After its list of files, `adopt.py --dry-run` prints `Where this project stands`: what the rules refuse in the existing code, the modules the checks recognise, documentation gaps, unfinished work, test files and an owners file. It writes nothing and starts no build. A row it could not measure says `NOT MEASURED`.
- A new page, [Adopt in an existing project](docs/existing-projects.md): the review of modules, public entry points, cycles, data boundaries, documentation, tests and ownership; the sequence before and after the install; and what each step leaves unverified.
- **Choose the simulator an iOS project's tests run on.** Set `COAST_STANDARDS_XCODE_DESTINATION` for one command, or `git config --local coast-eng-standards.xcode-destination` for a clone. The value is `id=<UDID>` or `name=<device name>[,OS=<version>]`. Every gate that runs tests uses it. `xcode_destination.py list` prints the simulators a project can use.
- The hook prints the test destination and how it was chosen before every Xcode test run.
- Two projects that test on the same simulator take turns. Different simulators run together.

### Changed

- **The quickstart separates the install from the compliance work.** The install takes about ten minutes plus one build. Bringing existing code into compliance is separate work, sized by the preview's measurement.
- The installer's closing lines say that installed checks are not compliance. Neither the preview nor the install says a project complies.
- The `modules` row and the docs say that the module count is what the checks recognise, never a number to reach, and that a count of folders is not a count of modules.
- With `--ci`, the installer no longer says the nightly deploy is scheduled. It says nothing was scheduled and names the commands that show and verify the pending checks.
- **An explicit simulator choice is never replaced.** A choice that names no simulator, several, or one that cannot run the app fails the tests with the simulators that would work. The tests do not run on another simulator or on the Mac.
- The automatic simulator choice keeps the deployment target and the device family when the project file states them, and breaks a tie by the simulator's id. A machine with no compatible simulator goes to the Mac without first asking for an iPhone 16 by name.
- **Xcode test selection reads the project, not file names.** The tests of an Xcode project are the test targets that depend on the changed targets, taken from the project file, the shared scheme and its test plan. A commit, a push and a full run select the same way and print the reason. Before, the finish-time check matched `<Name>Tests.swift` by name, and a push ran every test. The set-up steps are in `docs/options.md`, "Xcode projects".
- An Xcode project whose files do not prove which tests a change reaches runs the whole scheme and prints why.
- A selected `swift test` or `xcodebuild test` run that reports no test is not a pass: not judged at a commit, refused in a push or a full run. A whole run that reports no test fails.
- **A commit is refused when its finish-time check was not judged.** `own_checks.py --staged` and `--range` now exit 2 with `FAIL … own-checks:0:not-judged: <reason>` and the command that judges the files. Before, the commit went through. The causes: a time limit, a busy machine lock, an interrupted run, a missing hook, selected tests that ran nothing, and a run that ended before every piece reported.
- **A push under `after-merge` no longer says the build and tests run after the merge.** It says they did not run and are pending. The checks cannot know whether a runner exists.
- **The finish-time tests run the whole suite when no test selection is proven.** This covers a Swift package or Gradle project whose module graph gave no selection, a web test script that is not Jest or Vitest, and a Python change the import graph does not cover. Before, the tests were skipped and the check passed.

### Fixed

- The finish-time check on an Xcode project skipped the tests, as a pass, when no test file was named after a changed file.
- A finish-time run that exits 0 without a result for format, lint, types and tests is not judged. Before, it passed.
- An interrupted finish-time check stops its test processes, releases the machine lock and records the result as not judged.
- A web project with test files for a change and no test script reports the tests as not judged. Before, they were skipped.
- The installer preview no longer reports a scan that stopped early as nothing found.

### Upgrading

Run the installer again. Then:

- **Every project.** A commit whose finish-time check was not judged is now refused. Run the command the refusal prints. Exit 2 means the files are still not judged; it is never a pass.
- **Projects on `full_checks.where: after-merge`.** A push prints the build and the wider tests as `PENDING`. Before a deploy, run `python3 .coast-eng-standards/checks/nightly.py verify` in a clean checkout of the default branch. Deploy only the commit it prints as `VERIFIED`. Nothing is scheduled for you.
- **Xcode projects.** Run `python3 .coast-eng-standards/checks/xcode_graph.py describe --scheme <scheme>`. Until the project file, a shared scheme and its test targets prove which tests a change reaches, every test run takes the whole scheme and prints why. The steps are in [Xcode projects](docs/options.md#xcode-projects).
- **iOS projects.** The tests run on the simulator the hook prints. To use another on your machine, see [Choose the simulator](docs/options.md#choose-the-simulator). A choice the project cannot use now fails the tests.
- **Existing code.** `adopt.py <project> --dry-run` measures it without changing a file. See [Adopt in an existing project](docs/existing-projects.md).

## 4.8.3 — 2026-12-23

Find pending rule failures before builds and detect direct storage access in Swift screens.

### Fixed

- The new `check_rules.py --preflight` checks the index, pending edits and tree rules together before expensive builds. A tree-only scan now states its limited scope.
- Swift screens and their extensions are checked for direct database access even when no import was added. Existing screen violations can now block the tree check on iOS and macOS.

### Upgrading

Run the installer again and follow its printed preflight command before building. Review any existing Swift screen findings and move storage operations behind the data module. The normal commit hook and tests still apply.

## 4.8.2 — 2026-12-22

Find a project's modules only among the files git lists, so build output is never read as modules.

### Fixed

- **The module check reads only the files git lists.** It searched every folder on disk and skipped build and dependency folders by name, so a build folder under another name, such as a symlinked or renamed `.build`, had its package checkouts read as the project's own modules, and a shared module that imported one was refused. It now reads the same list as the rules scan: tracked files, plus new files that git does not ignore. Files inside a git submodule are not read.
- **A git-ignored folder no longer hides a Python project's modules.** An ignored folder with an `__init__.py` beside the project package was read as a second package, so the project's subpackages were not judged as modules. A Python project with such a folder may see module refusals that were missed before.
- **The whole-tree doc-comment count leaves out git-ignored folders.** `check_doc_comments.py --all` counted public declarations in build output and dependency checkouts whose folder had an unusual name.

### Upgrading

Re-run `adopt.py <project>`. No other changes are needed.

## 4.8.1 — 2026-12-22

Keep a project's theme path current when its theme file moves.

### Fixed

- **The installer follows a theme file that moved.** A project that moved its theme file, for example into a module, kept the old location in `.coast-eng-standards/paths.json`, so every scan refused the file as a second theme until a person edited the path. Run the installer again and it records the new location. It changes nothing else in the file.

## 4.8.0 — 2026-12-22

Make missing effects visible to callers and reviewers.

### Added

- **Callable deferred work.** All six platforms check changed named functions for common empty implementations and stale declarations. An explicitly deferred optional effect can return a distinct result while the surrounding feature keeps working.
- **Current inventory.** Run `python3 .coast-eng-standards/checks/project_docs.py --deferred` in an adopted project. Claude Code and Codex receive the same instructions. An upgrade reports possible gaps without authorizing product changes.

## 4.7.0 — 2026-12-22

Keep engineering decisions within the assigned task and check the limits set by the builder.

### Added

- **Optional limits on changed files.** A trusted runner can use `contract_guard.py --allow-change` to reject edits outside approved files or folders before running the verifier.

### Fixed

- **Fewer interruptions for engineering decisions.** Claude Code and Codex should follow explicit requirements and handle routine edge cases, recovery and minor interface choices independently. Questions are reserved for consequential unresolved decisions and required authorizations.
- **Respect the assignment.** Both agents and independent reviewers compare actual changes with the original instructions, corrections and exclusions. Startup notices no longer direct agents to fix unrelated issues.

## 4.6.0 — 2026-12-22

Keep product decisions with the builder and protect local work during agent sessions.

### Changed

- **Review the whole restructure.** Trace real user outcomes, compare simpler alternatives and check indirect effects across earlier changes. Bring product decisions to the builder directly, one at a time. Keep the technical record for the next engineer.
- **Use representative data safely.** Verify affected journeys in an isolated running build. Check every screen during a full design audit. A test instruction grants no access to production.
- **Respect chosen tools and destinations.** Agents keep personal model settings, preview installations and stage only reviewed files on the authorized branch. The quickstart leaves existing release directories in place.

### Fixed

- **Protect unfinished work during updates.** Once installed, the updater waits on dirty and detached checkouts. It checks the branch and the installer's file list and contents before staging. It preserves unexpected files in the release cache.
- **Require a direct deployment request.** Claude Code no longer treats status questions as approval. Device-test exceptions require the exact arguments. The hook saves a decision instead of the message. Older prompt files stay private in the Git directory for the owner to review.

## 4.5.0 — 2026-12-22

Keep temporary work bounded and protect the files needed for handoff.

### Added

- **Workspace housekeeping for Claude Code and Codex.** Agents limit temporary copies, preserve review evidence and report large leftovers. Routine cleanup excludes shared tools, databases and unpublished work.

### Changed

- **Respect local and review-only assignments.** Integration reminders distinguish outstanding work from permission to merge. Branch deletion requires separate authorization.
- **Writing guides work across models.** Both guides drop the model announcement. The installer keeps locally edited copies.

### Fixed

- **Discard temporary check files.** Refused pushes and retries clean up their own lists. Finish-time checks keep compact results and preserve diagnostics across a successful retry.
- **Protect long-running pushes.** An hour-old lock with a live owner or unknown contents stays in place.

## 4.4.4 — 2026-12-21

Keep incomplete verification visible and recognize nested source folders in Swift modules.

### Fixed

- **Git hooks report what ran.** A hook reaching its end no longer prints an all-green verdict after a timeout, an empty selection or a disabled check. Existing failure exits and the `NOT JUDGED` notice are preserved.
- **Swift documentation diagnostics keep their line numbers.** Escaped line breaks inside multiline strings no longer shift findings for later functions.
- **Swift module discovery follows explicit source roots.** When a package target declares `Modules/Shared/Sources`, nested folders such as `Theme` belong to that target in both the import check and the local reference. Conventional packages still discover individual targets under `Sources`.

## 4.4.3 — 2026-12-21

Report empty Jest and Vitest selections accurately and refuse empty retries.

### Fixed

- **Distinguish an empty test selection from a pass.** A Jest or Vitest run can exit successfully after excluding every requested file. The local checker now reports that result as unverified and leaves it out of the pass cache. The full runner reports an empty related selection as skipped and refuses an empty whole suite or retry.

## 4.4.2 — 2026-12-21

Prevent installed rules and agent instructions from failing a project's Prettier check.

### Fixed

- **Check the project's formatting without rewriting the standards.** A full Prettier run on web and React Native projects could fail immediately after installation. Skip the installed rules, checks, writing guides and managed instruction files. Keep project sources, ordinary documentation and unmanaged instructions in scope.

## 4.4.1 — 2026-12-21

Prevent deployment when verification was refused, empty or performed on a different checkout.

### Fixed

- **Keep a refused check from authorizing deployment.** The local runner now rejects uncommitted changes, a moved checkout, an unpushed default branch and verification without results. A previous fixer could mistake a refused check for a cached pass. The first verification after upgrading runs afresh and keeps the old timing history. Use a dedicated clean checkout and keep generated output out of the source tree.

## 4.4.0 — 2026-12-21

Generate a private module and function reference and document project workflows.

### Added

- **Generate a private project reference.** Installation and successful full verification refresh Markdown and JSON in Git metadata. The project documentation guide explains how to describe modules and functions, check coverage and verify user journeys. The generator also runs directly from any editor.

## 4.3.0 — 2026-12-21

Make the local verification and release path independent of hosted runners and model accounts.

### Changed

- **Run locally without a model account.** New installations leave the fixer command empty. The optional self-hosted workflow no longer starts a model or schedules a hosted fallback. Existing choices and workflow files stay in place. Check them before scheduling an upgrade.

## 4.2.0 — 2026-12-21

Verify module compatibility against independent consumer evidence.

### Added

- **Protect shared module contracts.** A trusted runner can compare designated consumer tests and fixtures between exact revisions and run an independent verifier. The guide and runnable TypeScript example cover permissions, error codes, data exposure, writes and retries. This optional step requires a project-owned reference and runner.

### Fixed

- **Report the limits of test scanning.** The testing and review guides now assign changes to expectations, removed assertions and compatibility decisions to independent review. The scanner catches specific added patterns.

## 4.1.0 — 2026-12-21

Support project instructions for Codex and make changed-code checks reusable across editors.

### Added

- **Use Codex directly.** Run the installer with `--codex` to add a maintained section to the project's AGENTS.md. Both editors use the same local rule files. The new `own_checks.py --worktree` command runs the configured checks for changed code without staging anything. Claude Code session hooks remain specific to Claude Code.

### Fixed

- **Reuse checks only for matching inputs.** Identical text in a different file can select different tests. The cache now checks the path, content and checkout metadata. It reuses unchanged work through staging and commit, and discards stale results after other changes.
- **Handle files without a Prettier parser.** A format check on changed files now respects Prettier's supported formats, including when the change contains a Git ignore file.

## 4.0.0 — 2026-12-21

Give Coast Engineering Standards a dedicated project directory and report push timings.

### Changed

- **Use a distinct project directory.** Version 4 moves the standards to `.coast-eng-standards/`. Run the installer explicitly. Review the migration instructions in docs/options.md for project scripts, runner labels, workflows, environment settings and scheduled jobs. Configured history branches stay intact. New installations use `coast-eng-standards-runs`.
- **See where a push spends time.** The pre-push log includes the seconds spent waiting for a lock, selecting the scope, running each command and completing the hook, including refusals. The troubleshooting guide starts with measurements.

## 3.4.0 — 2026-12-21

Test distinct behaviours and follow the configured verification schedule.

### Changed

- **Test behaviour at the boundary that proves it.** Cover every acceptance criterion and distinct failure. Reuse existing tests and avoid repeating the same assertion for each helper. The reviewer checks what a test proves.
- **Follow the configured verification schedule.** The testing rules and agent instructions no longer ask for a full run before every shared-file commit. The guide explains how to confirm the merged revision was checked before deployment.

## 3.3.0 — 2026-12-21

Make the agent's rule references portable across project checkouts.

### Added

- **Every checkout carries the numbered rules.** The installer keeps them in `.coast/rules/`. The project context imports the priority and platform files and lists when to read each specialist guide. Session start reports missing files.

### Fixed

- **Agent instructions work across machines.** The installer uses project-relative paths and links to the installed release. The starter template uses the same task index as the installer.

## 3.2.2 — 2026-12-21

Read GitHub rulesets correctly and distinguish branch protection from review settings.

### Fixed

- **The GitHub ruleset check reads the active ruleset.** Shell quoting had prevented the pre-push hook from looking up each ruleset by ID. It now checks branch exclusions and identifies unreadable details. A pull request can require zero approvals and use local checks.

## 3.2.1 — 2026-12-21

Keep built-in checks running under configured severity levels.

### Fixed

- **Built-in checks honour the configured severity.** An added-line check set to `ratchet` now counts findings in the whole tree. The module and route checks respect warnings and dated baselines. Default settings stay the same.

## 3.2.0 — 2026-12-21

Check the server-only guard on public Next.js module entries.

### Added

- **Next.js server entries need a guard.** The web module check looks for the side-effect import of `server-only` so Next.js can refuse client imports. It checks each package separately and leaves React Native and other web frameworks alone.

### Fixed

- **The web checks read complete import statements.** Adjacent imports and multiline re-exports count as dependencies. Comments and quoted examples no longer create dependencies or satisfy the server guard.

## 3.1.3 — 2026-12-21

Report effective rule coverage and distinguish resolved references from execution.

### Fixed

- **The verifier reports enabled checks accurately.** It uses the scanner’s severity and group settings. A warning or a disabled check no longer inflates the count of fully enforced rules. The verdict states what the verifier established and the rules index points to the live counts.

## 3.1.2 — 2026-12-21

Web route checks follow the same local imports as module checks.

### Fixed

- **Web routes and module checks resolve imports together.** A custom alias or workspace export could hide a real route. An import used only for types could make an unused view appear reachable.

## 3.1.1 — 2026-12-21

The rules scan can run on machines without Swift.

### Fixed

- **The pre-push rules scan runs even when Swift is unavailable.** Missing Swift package metadata leaves the build and tests unfiltered. Those steps still require their tools.

## 3.1.0 — 2026-12-21

Web and React Native projects can inspect which files the module check covers and enforce public entry points on shared modules.

### Added

- **Inspect the web and React Native module inventory.** Run `python3 .coast/checks/import_matrix.py --platform web --inventory` to see each root, its public entries and files the check leaves unassigned. Use `react-native` for Expo.

### Fixed

- **Shared modules keep their public boundaries on web and React Native.** Replace deep imports with public entries. The check treats `persistence` modules and loose `strings` folders as shared by default.

## 3.0.1 — 2026-12-20

The 3.0.0 notes now say that projects still below 2.9.0 install it through their old self-update.

### Changed

- **The 3.0.0 notes now say which projects install 3.0.0 on their own.** A project still below 2.9.0 with `auto_update` on installs it at its next session start, because older self-updates had no major-version guard.

## 3.0.0 — 2026-12-20

Modules connect only through designed interfaces, the module check is rebuilt to hold that on every platform, and the standards are renamed Coast Engineering Standards.

### Added

- **Module rules (MOD-1 to MOD-13) in every platform rules file.** Each module has a designed public interface; other modules use only that interface; an implementation depends only on other modules' interfaces; no cycles; the app is the composition root that wires implementations in and composes screens; shared modules never depend on features. MOD-12 and MOD-13 say, per platform, what an interface is and how modules call and react to each other (Apple: Observation, async/await, AsyncSequence; Android: suspend, Flow, StateFlow, api/impl modules; web: index and server entries, an outbox for reactions that must happen; React Native: Expo workspace packages; Python: package interfaces and an outbox).
- **A research page, `docs/research/modular-architecture.md`.** Every source behind the module rules, with quotes, the date read, where practitioners disagree and what could not be read, so a team or its AI agent can decide whether to follow the standard. Every architecture rule links to it.
- **The `no-modules` advisory.** A project with no feature module is told so on every push, a push of documents included. It never refuses a push.

### Changed

- **The module check (`import-matrix`) is rebuilt on the new model.** It refuses an import that reaches inside another module instead of using its front door, an implementation importing another module's implementation where that module has an interface, a dependency cycle (searched on web, React Native and Python, whose builds allow them), any import of the app, and a shared module importing a feature. It now reads tsconfig `paths` aliases such as `@/`, workspace package names, Xcode app projects and local Swift packages, and names Gradle modules by their path. A project with no feature module is not judged.
- **`.coast/module-kinds.json` has a version-2 shape: `app`, `module`, `interface`, `shared`.** Entries may be folder patterns (`src/modules/*`). The installer rewrites an older file, with `feature` becoming `module`.
- **Each module owns its strings.** DRY-3 and L-2 now say one catalog per locale per module, with only truly common words in a shared strings module. On web and React Native the catalog check accepts `<module>/locales/<lang>.json` and `<module>/locales/<lang>/<namespace>.json` anywhere, and still refuses a loose `messages.json`, `strings.json` or `translations.json` outside the strings home.
- **A-2 and Python's ARCH-2 point to the module rules.** The old wording, that features never depend on each other and only on domain abstractions, is gone, and so is ARCH-2's claim that the build refuses a cycle.
- **React Native rules build on Expo.** A-5 and A-7 name Expo Router as the navigation, and modules follow Expo's monorepo layout.
- **The name is now Coast Engineering Standards.** Documents, rules, printed lines and the GitHub repository (`Up-Coast/coast-engineering-standards`) use it; GitHub redirects the old addresses. The local folder, the cache folder, the `coast-standards` markers and the `COAST_STANDARDS_*` variables keep their names.

### Removed

- **The old layering judgments.** "Feature modules never import each other", "only the app target imports Data" and "Domain imports no UI or data framework" are no longer checked. Modules may call each other's interfaces.

### Upgrading

This is a major version. A project on 2.9.0 or later does not install it on its own. A project still below 2.9.0 with `auto_update` on installs it at its next session start, because older self-updates had no major-version guard; a project with no modules then gets only the advisory. To adopt it on purpose, run `adopt.py <project> --release 3.0.0`, then read what the module check reports. A project with no modules only gets the advisory. A project with modules may see new refusals for deep imports and cycles; fix them through each module's front door, or name module kinds in `.coast/module-kinds.json`.

## 2.9.0 — 2026-12-20

The self-update never crosses a major version on its own; a major is adopted on purpose, per project.

### Changed

- **The self-update never installs a new major version.** A session start that finds a release with a higher major version than the project's installs nothing and says so; the session follows the release the project carries. Adopt a major on purpose, per project, with `adopt.py <project> --release <version>` after reading its changelog.

### Upgrading

Nothing to do: a project with `auto_update` on installs this release at its next session start. Every project should reach this release before a 3.0.0 is published, because older releases' self-update would install a new major.

## 2.8.3 — 2026-12-20

The finish-time check runs an agent worktree's files in that worktree instead of linting them from the main folder.

### Fixed

- **The finish-time check (`own-checks-at-stop`) checks an agent's worktree files inside that worktree.** A subagent's edits in a worktree nested in the project (for example `.claude/worktrees/<name>`) were recorded against the main checkout and linted from there, where ESLint ignores the folder and reports every file as a warning, so the session could not stop. Those files are now recorded in their own worktree and checked there at stop, with that worktree's dependencies; none is skipped.

## 2.8.2 — 2026-12-20

README names the social venture as the Tech Access Initiative

The README names the owner's social venture as the Tech Access Initiative and links to its page.

### Changed

- `README.md`: the old venture name and its dead link are replaced.

## 2.8.1 — 2026-12-16

The writing skills put a plain-writing section first and cut repeated wording.

### Changed

- **The writing skills put the plain-writing rules first.** A new Plain writing section at the top of the guide skill lists the sentence patterns to cut, and the developer documentation skill points to it. This keeps filler and stock phrases out of documents agents write.

## 2.8.0 — 2026-12-14

A session's work ends merged into the default branch, and a pushed work branch no longer lets it stop.

### Changed

- **`unpushed-at-stop` compares with the remote's default branch, not the branch's own upstream.** A commit that is not on `origin/HEAD` (else `origin/main`, else `origin/master`) refuses the stop with "merge it into <default> and push <default>"; a pushed work branch does not count, and a branch with no upstream is no longer passed. The once-per-set-of-commits leniency stays, so an integration session can hold its commits until its single push. Uncommitted product source behaves as before. A repository with no remote default branch passes with a note.
- **The rules say the same.** `rules/07-documentation-git-process.md` and `rules/00-priority-rules.md` now say every session's work ends merged into the default branch and pushed in the same session; work may wait off it only while an integration session that will merge it is running; a branch whose work is on the default branch is deleted, locally and on the remote, at once; a branch is never the only copy of finished work. The project template's line on work branches says a pushed work branch is a backup only.

### Upgrading

Re-run the installer. No setting changes. A session that used to stop after pushing a work branch is now refused until it merges into the default branch and pushes it.

## 2.7.1 — 2026-12-09

A rule against waiting on a process with pgrep -f

### Added

- **A rule against waiting on a process with `pgrep -f`.** `rules/10-development-environment.md` now says not to loop until `pgrep -f "<name>"` finds nothing: the loop's own shell matches the pattern, so it never ends. Wait on a process id instead, with a time limit. Held by review.

## 2.7.0 — 2026-12-07

The default versioning convention is a rule, and each project can choose its scheme in the config.

### Added

- **A version rule, and a `versioning` setting for the scheme.** `rules/07-documentation-git-process.md` now says how an agent decides a release's version before it cuts any build: from what changed since the last release, never from the build number alone. The default scheme is semantic versioning: 0.x for beta releases, 1.0 for the first public launch, a minor version for new functionality, a patch version for bug fixes and very small changes only, a major version for something significant. The build number is a separate counter, never part of the version and never the patch number, and a product that has not launched publicly is never 1.0 or higher. A project on another scheme sets `versioning.scheme` in `.coast/config.json` to `calver` or `custom`; for `custom` the builder describes the scheme in `versioning.custom` and the agent follows that text. The installer writes the scheme into the project's agent context file. The rule is held by review; no check enforces it.

### Upgrading

Re-run the installer. It adds `"versioning": {"scheme": "semver", "custom": ""}` to `.coast/config.json` and keeps every value you set. Change `scheme` only if the project does not use semantic versioning.

## 2.6.0 — 2026-12-06

The server decides what an account may do, and the owner's own account is never blocked from testing in any build.

### Added

- **The server decides what an account may do, and the owner's own account is never blocked from testing.** Two rules in `rules/10-development-environment.md`. A developer or tester setting must reach the server, which obeys it for the owner's account alone. The owner's account, marked once on the server, gets the Developer menu in every build, with an access choice for the owner, the free experience and each paid experience.

### Upgrading

Nothing to run. In an app with a server, check that the Developer menu's access choice is sent to the server and that the owner's account carries its mark.

## 2.5.0 — 2026-12-06

The pre-push test run has no time limit: the tests-deadline check and tests_deadline_seconds are removed.

### Removed

- **The pre-push hook no longer stops a test run for taking too long.** It killed any run past `tests_deadline_seconds` (900 seconds by default) and refused the push, so a healthy run on a slow machine was killed. The test run now has no time limit, and its own exit status is the verdict. A Ctrl-C on the push still stops the run and its helpers. The `tests-deadline` check, its refusal message and the `tests_deadline_seconds` option are gone.

### Upgrading

Re-run the installer. A `tests_deadline_seconds` line left in `.coast/config.json` is ignored and can stay or be deleted. `own_checks.seconds`, the limit on the finish-time check, is unchanged.

## 2.4.0 — 2026-12-06

A nightly deploy that fails goes to the fixer agent and is run again.

### Changed

- **A nightly deploy that fails is handed to the fixer agent and run again.** Before, a failing `deploy.command` only sent one line to `notify.command`, so a deploy that a retry or a small fix would have finished waited for a person. The agent now gets the command, its exit status and the end of its output, finds the cause and fixes it, and the run starts again, up to `fixer.attempts` times. The builder is told only when the deploy still fails after that. The notify line now ends `exited N after K fix attempt(s)`.

### Upgrading

Re-run the installer. A `notify.command` that matches on the old line `the deploy command exited N (` needs the new wording. To keep the old behaviour, set `fixer.command` to `""`.

## 2.3.0 — 2026-12-05

An owner can let sessions deploy the server side straight from their work while the product has no test server.

### Added

- **A session may run the project's listed test deploy commands without being asked.** List them in `deploy.test_commands` (for example `["firebase deploy --only functions"]`), for a product that is not live, has no test server and cannot show new work on the builder's device until its server has it. The `deploy-needs-ask` session hook lets a command through when it starts with a listed command; every other deploy still needs the builder's ask. The default is an empty list, which changes nothing. Empty the list when the product is live or a test server exists.

### Upgrading

Re-run the installer. No other changes are needed.

## 2.2.3 — 2026-12-04

A new commit gets its own fix attempts

### Fixed

- **A new commit gets its own fix attempts.** A commit pushed after the fixer had used up its attempts on an earlier commit inherited that count, so the fixer never ran on it. Fix attempts now count per commit.

### Upgrading

Re-run the installer. No other changes are needed.

## 2.2.2 — 2026-12-04

A Fly deploy token is not a deploy; the CI template passes Prettier; runner notes

### Fixed

- **Creating a Fly deploy token is no longer taken for a deploy.** The `deploy-needs-ask` session hook read any `fly` command with the word for a deploy among its first words as a deploy. It now reads the subcommand, so a deploy with `-a app` before it is still held and making a token of that kind is not.
- **The CI template passes Prettier.** A project that checks YAML formatting refused the installed workflow until it was reformatted.

### Changed

- **Where the checks run covers the runner's environment.** It explains the `.path` and `.env` files, the macOS runner's security session that hides the agent's sign-in, and timing the suite before raising `tests_deadline_seconds`.

### Upgrading

Re-run the installer. A project that already reformatted its workflow keeps its copy.

## 2.2.1 — 2026-12-04

The standards' own test suite passes on machines without the Swift tools

### Fixed

- **The standards' own tests pass on a machine without swift-format and swiftlint.** One commit test ran the new finish-time check on a Swift fixture, and another loaded a module in a way Python 3.12 refuses. Nothing changes for adopters.

### Upgrading

No action needed.

## 2.2.0 — 2026-12-04

Agents' work is checked when they finish and at commit, the full checks can run after the merge on another machine, and deploys happen only on request or nightly after the checks pass.

### Added

- **Web: every page takes its header, navigation, footer and background from one shared shell with no second look.** A redesign that reached only some pages left a site showing two designs at once; now a redesign changes every page in the same release or does not ship.
- **An AI agent's own work is checked when it ends its turn.** The `own-checks-at-stop` session hook runs format, lint, types and the direct tests on the files the agent changed, and keeps the turn going while they fail. The `pre-commit` hook runs the same check on the staged code files, so it holds even when Claude Code was opened in another folder and the session hooks did not load. Set `own_checks.off` or `own_checks.seconds` to tune it.
- **The whole set of checks can run after the merge instead of inside the push.** With `full_checks.where` set to `after-merge`, the push to the default branch runs only the quick checks plus the finish-time check on content it has not passed, and the build and tests run on another machine. See https://up-coast.github.io/coast-standards/docs/where-the-checks-run/.
- **The whole test suite and the whole type check run once per set of commits.** Later runs take only what failed and what changed since, and the `full-run-once` session hook refuses a second whole run.
- **A nightly run checks the default branch, hands a failure to a fixer agent, and deploys when green.** A red default branch no longer waits for someone to notice. Set `deploy.command`, `fixer.command`, `fixer.attempts` and `notify.command`, then load the schedule `nightly.py schedule --print` prints.
- **An agent deploys only when the builder's own message asks for it.** The `deploy-needs-ask` session hook refuses a deploy command otherwise. Set the accepted words in `deploy.ask_words`.
- **Every run of the whole set is recorded, and `runs.py report` summarises them.** It prints the first-try pass rate, the failed checks, the seconds per check, and the hours each runner used this month with the month-end pace. The records live on their own branch, `runs.branch`, so they never start a check.
- **`xcode_cloud.py hours` shows the team's Xcode Cloud hours this month.** It reads the App Store Connect API, prints the pace against the 25 free hours, and exits 3 when the month is on pace to pass them. `xcode_cloud.py record` adds each finished Xcode Cloud build to the run records, so a commit Xcode Cloud passed is not checked again elsewhere.
- **CI templates for the run after the merge, installed with `adopt.py --ci`.** Web, React Native, Android and Python get a GitHub Actions workflow for a self-hosted runner with a capped daily GitHub-hosted fallback; iOS and macOS get an Xcode Cloud script.
- **A session that starts while the default branch is red says so in its first lines.** The agent fixes the default branch before other work.
- **A new page, Where the checks run, covers each setup, its costs, and the questions builders ask.** Read it at https://up-coast.github.io/coast-standards/docs/where-the-checks-run/.

### Changed

- **The standards' own test suite runs in parallel with `tools/run_tests.py`.** Test batches run in several processes at once, and the whole suite takes about three minutes. The repository's pre-commit hook uses it.

### Fixed

- **The test suite no longer hangs after the push-lock test.** Stopping a waiting push left the hook's second shell running and holding its output, so the suite waited on it.

### Upgrading

Re-run the installer (`adopt.py <project> --release latest`), or let the session-start update install it. The push keeps running every check until a person sets `full_checks.where` to `after-merge`; add `--ci` to install the CI template then. The three new session hooks (`own-checks-at-stop`, `full-run-once`, `deploy-needs-ask`) are on from the update; a person switches any of them off in `session_hooks.off`.

## 2.1.1 — 2026-12-02

A self-update no longer leaves or commits a Python cache folder in the project.

### Fixed

- **A self-update no longer leaves or commits a `__pycache__` folder in the project.** The updater and the session hook stop Python writing cache files beside the checks, and the update commit never includes one.

## 2.1.0 — 2026-12-02

Projects update themselves to the newest release at the start of every session, then fix their code for the new rules (small fixes now, larger ones after the builder says yes).

### Added

- **Projects update themselves to the newest release.** At the start of every Claude Code session, a project on an older release installs the newest one and commits it on its own, so agents never follow rules that are out of date. Set `"auto_update": false` in `.coast/config.json` to stay on one release. See https://up-coast.github.io/coast-standards/options/#automatic-updates.
- **New rules are applied to the existing code after an update.** The session is told what changed and what the new checks find (findings, files, folders). It fixes work sized 3 story points or less right away, and asks the builder before starting anything sized 5 or more.
- **`python3 .coast/checks/self_update.py`** runs the same update by hand, for work outside a Claude Code session.
- **A build installed straight onto a device works like one run from Xcode.** Nothing is paywalled, sign-in works, and every token the live server checks is accepted. Builds that needed a registered debug token left the builder with an app they could not use.
- **Every app shows its version and build number in Settings, in every build.** A person reporting a problem can say which version they are on.
- **Every app has a Developer menu on builder builds:** run onboarding again, switch between the RevenueCat plans, build details and server checks, reset to a fresh install, and report a problem. Apps with Beacon wire Beacon's menu (Beacon 0.16.1 or later: https://github.com/Up-Coast/beacon/releases/tag/v0.16.1).

### Changed

- **The person using Coast Standards is called the builder** in every document, rule and refusal message (it was "the owner"). Config keys such as `owner.name` and the `--owner` flag keep their names, so nothing in an adopted project changes.
- **The newest release is the version on `main`.** `--release latest` and the self-update read `CHECKS-VERSION` on `main`, and download from `main` when a version's tag is not published yet. Releases stopped publishing after 1.13.0 while CI's test run failed, so `latest` had been installing 1.13.0.
- **CI publishes each release without waiting for its test run.** The pre-push hook already runs the full suite before `main` moves.
- **The `rules-at-start` session hook may run for up to 600 seconds**, because an update runs the installer.

### Fixed

- **CI's test run passes on Linux again.** One test measured every tool step, and on Linux the missing Swift formatter stopped the measuring before the step under test.

## 2.0.3 — 2026-12-02

A ticket is closed in the same turn its work reaches main

### Added

- A ticket is closed in the same turn its work reaches main, with what is unproven said in the closing comment. Tickets left open to wait for the owner's testing stayed open after the session that merged them ended.

## 2.0.2 — 2026-12-01

The duplicated-code check skips the scanner's non-code path classes, a project's own included.

### Changed

- The duplicated-code check skips exactly what the scanner calls not code: the `tests`, `plans`, `docs`, `generated` and `design_bundle` path classes, with a project's own `.coast/paths.json` merged in. A folder a project marks as plans is no longer counted as code. The test and design globs move from the layout table into those classes (`**/*Tests/**` joins the iOS and macOS test class; `**/design_handoff*/**` joins every design bundle class). `check_rules.py --non-code-globs` prints the list.

## 2.0.1 — 2026-12-01

Design exports (design/, design_handoff*/) are not counted for duplicated code.

### Changed

- Design exports are not counted for duplicated code: `design/` (the folder the scanner already treats as a design bundle) and `design_handoff*/` folders, which a design tool exports with its own copy of its support scripts in each one. They are drawings handed to the developer, not the project's code.

## 2.0.0 — 2026-12-01

Duplicated code has no allowance: every copy outside tests refuses the push; test code is not counted.

### Changed

- **Duplicated code has no allowance.** The pre-push `jscpd` seat refuses every duplicated block outside tests, and lists each one. There is no clone baseline and no deadline: a project that already has copies fixes them before its next push to the default branch. `adopt.py` reports the count and removes `.coast/jscpd-baseline.json`; `--lower-baselines` writes only the ratchet baseline.
- **Test code is not counted for duplication.** The layout table's `jscpd_ignore` lists test paths (`Tests/`, `tests/`, `test/`, `*Tests/`, `androidTest/`, `__tests__/`, `*.test.*`, `*.spec.*`, `test_*.py`, `*_test.py`).

## 1.21.1 — 2026-12-01

test-criterion-tag skips sample tests written inside quoted literals.

### Fixed

- `test-criterion-tag` skips test declarations inside quoted literals. A test that writes a sample project's tests out as text was refused for every sample test without a criterion, so the lines around such a sample could not be reformatted.

## 1.21.0 — 2026-12-01

Two test rules read what a test does: hermetic-test looks for network calls, test-weakened skips quoted sample code.

### Changed

- `hermetic-test` looks for network calls (`URLSession.shared`, `fetch("http…")`, `requests`, `httpx`, `OkHttpClient`, `axios`), not for web addresses. A test that checks the address a request is built for, or feeds an address in as data, reaches no service; the rule refused those lines, so a reformat of such a test could not be committed.
- `test-weakened` reads code outside quoted strings. A test that writes a sample project's test file out as text (with `XCTAssertTrue(true)` in it) is not a weakened test. A signature takes this with `"outside_strings": true`.

## 1.20.1 — 2026-11-30

The pre-push build seat works again for Xcode projects with a build-warnings baseline.

### Fixed

- The pre-push build seat for Xcode projects with a build-warnings baseline works again. It passed a word where the warnings check expects a file, so every push from such a project was refused with "No such file or directory: 'count_warnings'".

## 1.20.0 — 2026-11-11

A refused push ends with what failed and keeps its whole output; a retry runs only the failed tests

### Added

- The pre-push hook keeps its whole output in `<git dir>/coast-gate/last-push.log` and ends a refused push with the failure lines and the log's path. Until now the failing test names scrolled away, and a session that kept only the last lines ran the whole suite again to find them.
- A retried push runs only the test files that failed plus the tests the changes since then reach (jest and vitest), when the remote tip has not moved. Until now every retry ran the whole related set again, which on a change to a shared layout meant hundreds of test files for one fixed test.

## 1.19.1 — 2026-11-10

The pre-push rules scan works on a new repository's first push.

### Fixed

- The pre-push rules scan no longer fails on the first push of a new repository whose adoption commit is its first commit. `git rev-parse` printed the unresolved `<commit>^` before the fallback ran, so the scan received two bases.

## 1.19.0 — 2026-10-30

Priority rule 10: a recorded decision stands until the owner reverses it in the current conversation.

### Added

- Priority rule 10 gains a standing decision: a decision recorded in the code or the docs stands until the owner reverses it in the current conversation; a plan carries it forward, a builder never reverses it, and a verifier checks the live behaviour, not only that the change matches the plan. Until now a plan written from the code could undo a recorded performance decision and no check caught it before production slowed.

## 1.18.0 — 2026-10-30

unpushed-at-stop refuses a set of unpushed commits once per session, then notes it until the next commit.

### Changed

- `unpushed-at-stop` refuses a set of unpushed commits once per session, then passes with a one-line note until a new commit arrives. Until now it refused at every turn, so an integration session that holds many commits and pushes once at the end was pushed into early, repeated pushes that each ran the full gate and queued behind every other session's. Uncommitted source changes are still refused every time.

## 1.17.1 — 2026-10-29

adopt.py never records its own hooks directory as a project's previous hooks.

### Fixed

- `adopt.py` no longer records this layer's own hooks directory as a project's previous hooks when `core.hooksPath` names it by another spelling (an absolute path). A re-adopt had left a pre-push that ran the gate a second time from inside the first; a record an earlier adopt left is removed.

## 1.17.0 — 2026-10-29

A push that updates only work branches runs no check.

### Changed

- A push that updates only work branches runs no check at all. Until now the linter, the formatter, the scanner with its tree-wide ratchets and the duplicate-code check ran on every push, so a session could be refused a push of its own work in progress for debt elsewhere in the tree, and non-compiling work could not be saved to its branch. The push to the default branch is unchanged: it judges every commit it brings in. The owner's decision: a team's branches carry work in progress; the integration is where the checks belong.

## 1.16.0 — 2026-10-24

Three checks for Apple projects: catalog strings and view model ownership.

### Added

- Three checks for Apple projects: `format-on-catalog-string` refuses `String(format:)` filled from a catalog string, `view-model-in-presentation` refuses an observable view model built inside a `.sheet`, `.fullScreenCover`, `.popover` or navigation destination, and `view-model-in-let` refuses a view that builds its own view model into a `let` or plain `var` instead of `@State`; each would otherwise wait for a reviewer to find a sentence the catalog cannot translate or a model that loses its state.

## 1.15.0 — 2026-10-21

The pre-push hook runs the test seats last

### Changed

- The pre-push hook runs the test seats last. Every other check, the project's own earlier hook included, runs first, so a quick check never refuses a push after a long test run. The earlier hook sees `COAST_GATE=1` and can leave the tests to the gate.

## 1.14.0 — 2026-10-21

The duplicate-code check runs on every push; rule 1 spells out the DRY steps

### Changed

- The duplicate-code check (`jscpd`) now runs on every push, work branches included; only the build, the tests and the doc-comment count are held for the push to the default branch. A copied block now stops the push of the session that wrote it, instead of surfacing for the first time at the integration push.
- Priority rule 1 (DRY) now states the steps: search for existing code before writing, reuse it or extract the shared piece, never copy and edit, and run the duplicate-code check before calling work done.

## 1.13.0 — 2026-10-21

Rules for running background agents: two at a time, own worktrees, one integrator.

### Added

- Rules for running background agents (`rules/06-testing.md`, `rules/07-documentation-git-process.md`): at most two at once and one when free memory is low; a builder tests only what it changed; each agent works in its own worktree, commits locally and never pushes, deploys or migrates; one integrator runs one type check, one full suite, one deploy, one migration, one merge to main and one push; a worktree is removed as soon as its branch is merged.

## 1.12.4 — 2026-10-14

The duplicate-code check skips database migrations.

### Changed

- `jscpd` no longer reads any `migrations` folder (`**/migrations/**` in the layout's ignore list). An applied migration is frozen, and a migration that changes a database function restates the whole function, so a copy there is required and can never be extracted. Before, every such migration added clones that blocked the push to the default branch until the baseline was raised. Application code, tests and scripts are still checked. An upgraded project's clone count falls: lower the baseline with `adopt.py <project> --lower-baselines`.

## 1.12.3 — 2026-10-14

The unreached-view check knows web file-based routing, and the second-theme-file check needs styling content as well as a theme file name.

### Fixed

- `scan:unreached-view` on the web platform now knows file-based routing (issue #2). A file named `page`, `layout`, `template`, `error`, `not-found`, `loading`, `global-error` or `route` under `app/` or `src/app/`, a Pages Router file, a Remix or React Router route module and a Vite `main`/`index` entry are routes; the check follows their imports (relative, the `@/` alias, re-exports) and treats every view on that graph as reached. A view in a file no route reaches is still reported, and `not-mounted-yet:` still suppresses.
- `scan:second-theme-file` on the web and react-native platforms no longer refuses a file only for its name. A `tokens.ts`, `theme.ts` and the like is a theme file only when it holds styling: a hex colour, a `px` or `rem` value, a font family or a `--css-variable` declaration.

## 1.12.2 — 2026-10-13

The doc-comments check reads four Swift declaration shapes it used to miss.

### Fixed

- The `doc-comments` check now reads four Swift declaration shapes it used to miss, matching the compiler's own parser: a multi-name binding (`public var x, y: T` is two declarations), a backticked name (`default`), a type header wrapped onto a second line (the body is still opened), and a dotted extension name (`extension A.B` is `A.B`, not `A`). An upgraded project may see new missing-doc-comment findings.

## 1.12.1 — 2026-10-13

Every rule file is rewritten to be short: one sentence per rule, with every id, check and requirement kept.

### Changed

- **Every rule file is rewritten to be short enough for an agent to hold.** Each rule is now one imperative sentence and its check tag, with a reason only where it is not obvious. Origin stories, dates, quotes and examples that restate a rule are gone; every rule id, check tag and requirement is kept.
- **The rules say which files an agent holds and which it looks up.** `00-priority-rules.md` and the platform file (`docs/domain-rules.md` in a project) are always loaded. Every other numbered file, `PROJECT-TYPES.md` and `types/` opens with a "Read this when …" line, and the CLAUDE.md block the installer writes says the same.
- **Check tags no longer carry a source name.** A tag now reads `[check: review]`. The guides the rules are drawn from are listed once, under Sources in [rules/README.md](https://github.com/Up-Coast/coast-standards/blob/main/rules/README.md).
- **Each rule file's size, in bytes, before and after this release:**

| File | Before | After |
|---|---|---|
| `rules/00-priority-rules.md` | 10,109 | 3,645 |
| `rules/01-working-style.md` | 5,396 | 2,698 |
| `rules/02-architecture-and-code.md` | 8,936 | 4,234 |
| `rules/03-security-owasp.md` | 6,616 | 3,377 |
| `rules/04-localization.md` | 2,172 | 982 |
| `rules/05-design-and-ui.md` | 5,444 | 2,631 |
| `rules/06-testing.md` | 17,023 | 8,432 |
| `rules/07-documentation-git-process.md` | 12,970 | 6,530 |
| `rules/08-auditing-and-completeness.md` | 12,321 | 5,716 |
| `rules/09-models-and-agents.md` | 3,022 | 1,400 |
| `rules/10-development-environment.md` | 2,158 | 991 |
| `rules/PROJECT-TYPES.md` | 5,048 | 2,390 |
| `rules/types/backend-service.md` | 4,543 | 2,147 |
| `rules/types/data-and-ml.md` | 4,681 | 2,251 |
| `rules/platform/domain-rules-ios.md` | 24,338 | 12,200 |
| `rules/platform/domain-rules-macos.md` | 26,551 | 13,408 |
| `rules/platform/domain-rules-android.md` | 24,351 | 12,600 |
| `rules/platform/domain-rules-react-native.md` | 24,730 | 13,089 |
| `rules/platform/domain-rules-web.md` | 23,101 | 13,231 |
| `rules/platform/domain-rules-python.md` | 14,948 | 9,646 |
| `rules/platform/ai-features.md` | 12,532 | 6,190 |
| `rules/platform/shared/*.md` (12 files) | 17,474 | 8,894 |

### Removed

- **Five rules that repeated another rule in the same file are merged into it.** In `05-design-and-ui.md`, "Status and colour, concretely" is part of "Color is never the only signal". In `07-documentation-git-process.md`, "Secret-scan before a first push" is part of "Repos are private in the owner's organization", "Hosted CI is optional" is part of "CI confirms; it never discovers", "Every change updates the documents that describe it" is part of "Docs ship WITH the feature, not after", and "Documents are created only in defined types" is part of "One predictably-named document per subject". Each kept rule carries the merged rule's checks.

### Upgrading

Re-run `adopt.py <project>`. It replaces `docs/domain-rules.md` with the shorter file; an edited copy is kept as `docs/domain-rules.v<release>.md`, so copy your own rules across from it.

## 1.12.0 — 2026-10-13

A new priority rule, fix the class and not the instance, and DRY-5 now covers routing.

### Added

- **A new priority rule: fix the class, not the instance.** A defect report names one place, but the defect is rarely only there. The agent now searches for every other place with the same shape, fixes them through one shared piece of code, checks the error, cancel, keyboard and cold-load paths together with the success path, and adds a guard. A second rejection of the same area is an architecture task, not another patch.

### Changed

- **DRY-5 now names routing.** One module decides where a screen, overlay or action goes next, including Back, Close, Cancel and the error path, and a screen never names its own destinations. Error and after-save paths are listed as shared behaviour. The change is in the web, iOS, Android, macOS and React Native rules documents.

### Upgrading

Re-run `adopt.py <project>`. No other changes are needed.

## 1.11.0 — 2026-10-13

The commit-msg hook no longer asks for a model trailer.

### Removed

- **The commit-msg hook no longer asks for a model trailer.** A commit from an agent session used to be refused unless it ended with a `Co-Authored-By: Claude <model>` line; the rule and its check are gone, and no attribution line is asked of any commit. The hook still refuses a missing subject or one over 100 characters. An `attribution-trailer` entry left in `session_hooks.off` does nothing and can be deleted.

### Upgrading

Re-run `adopt.py <project>`. No other changes are needed.

## 1.10.1 — 2026-10-12

The shipped SwiftLint configuration no longer asks for the opposite of the formatter.

### Changed

- **The brace of a multi-line condition, signature or type header follows the formatter.** swift-format writes that opening brace on its own line; SwiftLint's default `opening_brace` rule refuses exactly that, so no edit satisfied both checks and an agent used all its tries. `enforcement/lint/swiftlint.yml` now sets `ignore_multiline_statement_conditions`, `ignore_multiline_function_signatures` and `ignore_multiline_type_headers`, so the formatter owns line layout.

### Upgrading

Copy the `opening_brace:` block from `enforcement/lint/swiftlint.yml` into your project's `.swiftlint.yml`; the file is yours to edit, so `adopt.py` does not overwrite it.

## 1.10.0 — 2026-10-02

A push of work branches runs only the fast checks; the full battery waits for the push to main.

### Changed

- **A push of work branches runs only the fast checks.** When a push names no default branch and no tag, the build, the tests, jscpd and the doc-comment count print `HELD for the push to main` and do not run. The rules scan, lint, format and gh-ruleset still run. A push that includes the default branch runs everything and checks every commit it brings in, so nothing reaches it untested. Work can now be pushed every time it is committed, and sessions sharing one checkout no longer queue behind each other's full test runs.

### Upgrading

Re-run `adopt.py <project>` to take the new pre-push hook and the updated project CLAUDE.md section.

## 1.9.9 — 2026-10-02

After a failure, re-run only what failed.

### Changed

- **Testing cadence: re-run only what failed.** When a run has passed everything except some tests, the next run is those tests plus the tests for code changed since, never the whole set again. A push or merge gate records which tests passed and failed on which commit and runs only the fast checks, last time's failures and the tests touched since the last passing run; it may never skip a test that failed last time. The full suite runs once per integration, not per feature or per push (`rules/06-testing.md`, Cadence).
- **Parallel sessions do not share one mutable test database without coordination.** A migration applied to a shared test database before its branch merges breaks other sessions' tests; give each stream its own test data or schema where practical, or sequence full runs and record which unmerged migrations are on it.

### Upgrading

Nothing to re-run. A project whose push gate re-runs whole test sets on every push should change the gate to match.

## 1.9.8 — 2026-09-20

README says who makes this and links the free course

### Changed

- **The README says who makes Coast Standards and links the free course.** A short "About Up Coast"
  section at the foot, next to the licence: what the free six-week app strategy course is and who it
  is for. Nothing about the rules or the checks changed, so a project on any version is unaffected.

## 1.9.7 — 2026-09-18

The guide-writing skill loads for guides only.

### Changed

- **`write-a-guide` no longer loads for every request that says "document".** Its description now says to judge by what the document is for. Requirements, specs and briefs written for another agent, plans, task lists, decision records, findings and audits are named as not guides, and "when in doubt, load it" is gone. A brief for an agent is written in the form that agent works from.

### Upgrading

Re-run `adopt.py <project>` to take the updated skill. Nothing else changes.

## 1.9.6 — 2026-09-17

The test time limit's kill reaches every helper on a shell without job control.

### Fixed

- **The test time limit's kill now reaches every helper on a shell without job control too.** On a `sh` that cannot give the run its own process group (dash, as on Debian and Ubuntu), the kill listed the processes under the runner wrongly and a helper could survive the push's refusal, holding its output open. The list is now taken once, correctly, and the same list gets TERM and then KILL.

### Upgrading

Re-run `adopt.py <project>`. No other changes are needed.

## 1.9.5 — 2026-09-17

The test time limit holds under load, and parallel work streams share their pieces first.

### Added

- **Parallel work streams that build the same kind of thing do not run at once.** One lands on main before the next is cut, or the shared pieces are committed first in a small serial commit both streams cut from and each stream's brief names them. The duplicate-code check measures one branch, so copies made on two branches only show at the merge: the merge of parallel streams is measured over the merged tree before it reaches main, and a plan that fans out carries a named "shared pieces first" step. Rule 06, Cadence.

### Fixed

- **The pre-push hook's test time limit now holds under load and kills every helper.** The limit is read from the clock, not counted in one-second sleeps, so a machine busy enough to starve the hook no longer stretches it. The test run is its own process group and is stopped children first, TERM then KILL, so a helper that ignores the first signal or outlives its runner cannot keep the push open. Ctrl-C on the hook stops the run too.

### Upgrading

Re-run `adopt.py <project>`. No other changes are needed.

## 1.9.4 — 2026-09-18

Hosted CI is optional, and its cost is part of the decision.

### Added

- **Hosted CI is optional, and never the only place a check runs.** The local pre-push hook is the gate; hosted CI repeats it for confirmation. A project that runs no hosted CI at all is compliant, as long as the hook runs the same checks.
- **Know what a hosted run costs before scheduling one.** Hosted minutes are usually one allowance shared across every private repository an owner has, and a macOS runner spends it about ten times faster than a Linux one. When the allowance runs out, every workflow in every private repository stops starting — so one project's untrimmed CI takes every other project's checks down with it. Run on the smallest runner that works, cancel superseded runs, skip runs for changes that cannot break the build, and prefer the local hook. A tool that ships workflows does not install them without being asked.

### Upgrading

Nothing to install. If a project runs hosted CI on a shared allowance, check its triggers: a full suite on every push, and any schedule measured in minutes, are the two that empty an allowance without anyone noticing.

## 1.9.3 — 2026-09-17

The writing guides name the model they are tuned for.

### Changed

- **The writing guides name the model they are tuned for.** `write-a-guide` and `write-developer-documentation` are tuned for Opus 5 at medium effort. An agent that loads either one now tells the person it works for which model and effort level it is running on, so they can switch models when it differs.

### Upgrading

Re-run the installer with `--release latest` to take the updated guides. Nothing else changes.

## 1.9.2 — 2026-09-16

Every version is published as a GitHub release.

### Changed

- **Every version is published as a GitHub release.** CI now publishes a release for each merge to main, with the version's changelog section as its notes, so `adopt.py --release latest` always installs the newest version. The release workflow stays for publishing a version that is missing from the releases page.

### Upgrading

Nothing to do. `--release latest` now follows every version.

## 1.9.1 — 2026-09-16

A rewritten introduction in the README.

### Changed

- **The README's introduction is rewritten.** It explains why this project exists and how it is meant to be used.

### Upgrading

Nothing to do.

## 1.9.0 — 2026-09-16

A rule that testing leaves no mess in anyone's inbox.

### Added

- **Rule: testing leaves no mess in anyone's inbox.** Work that sends email or notifications uses test-only addresses that a filter removes on arrival, and trashes anything that got past the filter when it ends. A scheduled job that fails on every run is a defect to fix or switch off, not noise to filter. The rule is in `rules/06-testing.md`.

### Upgrading

Nothing to do. The numbered rules are read in place from the standards repo, so reviews apply the new rule from this version on.

## 1.8.0 — 2026-09-16

Rules for keeping documentation current, and a test that holds the settings reference to the code.

### Added

- **Rule: every change updates the documents that describe it.** A change to a behaviour, command, flag, setting, file location or message updates the README, guides, settings references, troubleshooting pages, diagrams and changelog in the same change. The rule is in `rules/07-documentation-git-process.md`.
- **Rule: documents follow the project's writing instructions.** Agents write and update documents by the installed writing guides, or by the project's own instructions when the guides are switched off.
- **The settings reference is checked against the code.** A test fails when an installer flag, a setting, a layout key or a switchable name is missing from `docs/options.md`.

### Fixed

- **The settings reference lists every layout key and the writing-guides question.** `lock_name`, `temp_prefix` and `env_prefix` were missing, and the `--init` description left out the writing guides.

### Upgrading

Nothing to do. The numbered rules are read in place from the standards repo, so reviews apply the new rules from this version on.

## 1.7.0 — 2026-09-16

A rule for versions and build numbers.

### Added

- **Rule: versions and build numbers.** A version names a release and changes only when a release is cut: patch for fixes, minor for new features, major for breaking changes. Every build gets a new, never-reused build number that records its commit. A repository installed straight from git, like this one, raises its version on every merge instead. The rule is in `rules/07-documentation-git-process.md`.

### Upgrading

Nothing to do. The numbered rules are read in place from the standards repo, so reviews apply the new rule from this version on.

## 1.6.3 — 2026-09-16

Every merge to main is a new version, and publishing a release is a separate step.

### Changed

- **Every merge to main is a new version.** `python3 tools/version.py bump patch|minor|major "<summary>"` raises `CHECKS-VERSION`, writes the version's changelog section and stamps the rule files. The pre-push hook refuses a push to main that does not raise the version, and CI tags every version `v<version>` once the checks pass.
- **Publishing a GitHub release is a separate, manual step.** A tag no longer publishes a release. Run the release workflow by hand and name the version. `adopt.py --release <version>` installs any tagged version, and `--release latest` installs the newest published release.

### Upgrading

Nothing to do. Adopted projects are not affected.

## 1.6.2 — 2026-09-16

One version number for everything: the rules files carry the release number.

### Changed

- **The rules files carry the release number instead of a separate rules version.** The first line of each platform rules file now names the release in which its text last changed, for example `<!-- coast-standards-release: 1.6.0 -->`. The installer compares these as release numbers and treats the old `coast-rules-version: 9` stamps as older, so an unchanged project copy is updated without a backup.

### Fixed

- **Python projects now receive rule updates.** The Python rules file had no version stamp, so the installer never upgraded a Python project's copy. An unstamped copy is upgraded while it is still the one the installer wrote.

### Upgrading

Re-run `adopt.py <project>`. Your `docs/domain-rules.md` gets the new first line. If you had edited it, your copy is kept as `docs/domain-rules.v<old stamp>.md`.

## 1.6.1 — 2026-09-16

A wording fix in the `CLAUDE.md` block.

### Fixed

- **The `CLAUDE.md` block starts with a capital letter when no product name is set.** It used to open with "this project follows".

### Upgrading

Re-run `adopt.py <project>`. No other changes are needed.

## 1.6.0 — 2026-09-16

Writing guides for AI agents, clearer documentation, and platform rule sections written once.

### Added

- **Writing guides for AI agents.** The installer adds two Claude Code skills to `.claude/skills/`: `write-developer-documentation` and `write-a-guide`. Agents follow them when they write documentation, and the `CLAUDE.md` block points to them. They are guidance, not checks. Switch either off with `writing_guides.off` in `.coast/config.json` if your project already has documentation instructions.
- **Sections shared by several platforms are written once.** They live in `rules/platform/shared/`, and `tools/build_rules.py` fills them into each platform file. A test refuses a platform file that no longer matches, and a section copied by hand into two files.

### Changed

- **The documentation is shorter and easier to follow.** The README, the guides and the rule documents were rewritten in plain words, with steps, tables and one line per paragraph. No rule changed what it requires.
- **The rule documents are at rules version 9.** Re-running `adopt.py` replaces a project's `docs/domain-rules.md` with the new wording and saves the old copy as `docs/domain-rules.v8.md`, so any edits you made are still there to copy across.

### Fixed

- **The installer works from a git worktree of the standards repo.** It used to treat a worktree as a downloaded release, so `--release` installed the worktree's own files and the recorded version was wrong.

### Upgrading

Re-run `adopt.py <project>`. It replaces your `docs/domain-rules.md` with the rules version 9 wording and saves the old copy as `docs/domain-rules.v8.md`. To keep your own documentation instructions, add both writing guide names to `writing_guides.off` in `.coast/config.json` before you re-run it.

## 1.5.0 — 2026-09-16

The pre-push hook stops a hanging test run, and a new installer option updates the baseline files after a count goes down.

### Added

- **`adopt.py <project> --lower-baselines` updates the baseline files after a count goes down.** When a count of existing problems goes down, the push is refused until the baseline file matches, and agents are not allowed to edit that file. This option updates only the two baseline files, only ever lowers a number, and installs nothing else, so an agent can run it. The refusal message now names this command.

### Changed

- **The pre-push hook now stops test runs that take longer than 15 minutes.** A hanging test used to block the push forever with no message. The hook now stops the run, refuses the push, and says a test is hanging. Set `tests_deadline_seconds` in `.coast/config.json` to allow longer runs.
- **Log files are no longer checked for duplicate code.** Saved build logs were reported as copied code and blocked pushes. Files ending in `.log` are now skipped.

### Upgrading

Re-run `adopt.py <project>`. No other changes are needed.

## 1.4.0 — 2026-09-15

The scanner refuses a screen or component that no part of the app displays.

### Added

- **New check: every public view or component must be used somewhere in the app.** A view that is only shown in a debug gallery, a preview, a storybook or a test is refused at push. This catches screens that were built and tested but never connected. A view behind a feature flag counts as used. To defer one on purpose, add `not-mounted-yet: <the task that will add it>` in the comment above its declaration. Applies to SwiftUI views, Jetpack Compose screens and exported React components.
- **New path class `gallery`** for component catalogues, previews and storybooks. The user-facing text check no longer flags labels in those files. A project can change which paths it covers in `.coast/paths.json`.
- **Rule: every failure path has a test.** Each outcome a model, network call or file read can return needs a test of what the person sees and can do next.
- **Rule: a screen task is done only when it works in the built app.** The builder uses the screen in the running product, including the window, title, settings, navigation and relaunch, and saves screenshots.

### Upgrading

Re-run `adopt.py <project>`. The new check may refuse views that nothing displays. Connect each one, or mark it `not-mounted-yet`.

## 1.3.0 — 2026-09-09

The pre-push hook checks only what a push changed on every platform, not just Swift.

### Changed

- **Android pushes build and test only the affected Gradle modules.** The hook reads the modules from `settings.gradle` or `settings.gradle.kts` and their `project(':x')` dependencies.
- **Web pushes test only the affected npm workspaces.** The hook reads the workspaces from the root `package.json` and runs `npm test -w` for each affected one.
- **Web pushes with Jest or Vitest run only the related tests.** The hook passes the changed files to `jest --findRelatedTests` or `vitest related`, with or without workspaces.
- **Python pushes run only the test files that import the changed code.** The hook follows imports through the project, including the `src` layout and relative imports, and says so when no test is affected.
- **ktlint checks only the changed files**, like the other formatters.

`tsc`, `mypy`, `npm run build` and `detekt` still run on the whole project when code changed.

### Upgrading

Re-run `adopt.py <project>`. No other changes are needed.

## 1.2.0 — 2026-09-09

The pre-push hook checks only what a push changed.

### Changed

- **A push that changes only documents skips the code checks.** Documentation, plans and other text files skip the build, tests, linter, formatter, whole-project scan and duplicate-code check, so the push takes seconds. The scanner still reads the added lines, and the protected-branch check still runs.
- **A push that changes code checks only that code.** The linter and formatter check the changed files. On a Swift package, the build and tests cover the changed targets and every target that depends on them. A change to the checks, a linter config, a baseline or `Package.swift` runs everything. Set `COAST_SCOPE=all` to always run everything, for example in CI. Xcode projects still build and test the whole project.
- **Baselines for warnings, lint and formatting findings now count per file.** A push that checks only some files is compared against those files' counts, and a new finding names its file.

### Upgrading

Run `adopt.py <project> --measure-tools` once to record the per-file counts. Until you do, those checks run on the whole project. Re-measuring never raises a count.

## 1.1.1 — 2026-09-08

Python projects can complete their first push.

### Fixed

- **The Python linters no longer report the standards' own files.** The seeded `ruff.toml` and `mypy.ini` checked the `.coast/` folder, so a first push could not pass. The seeds and the pre-push hook now skip that folder.
- **The layering check works on Python projects.** It used to stop the push with "unknown platform". It now treats a package's subpackages as modules, and matches module names without regard to case.

### Changed

- **Linter seeds can use layout values**, such as `{state_dir}`, so they match a project that moves the `.coast/` folder.

### Upgrading

Re-run `adopt.py <project>`. If you edited `ruff.toml` or `mypy.ini`, the installer leaves them alone. Add `extend-exclude = [".coast"]` to `ruff.toml` and `exclude = ^\.coast/` to `mypy.ini` yourself.

## 1.1.0 — 2026-09-08

A settings file for turning checks off, and one folder for everything the standards install.

### Added

- **A settings file, `.coast/config.json`.** The first install at a terminal asks once which rules, pre-push checks and session hooks to switch off. Everything is on by default. `--yes` skips the questions and `--init` asks them again. A setting can lower a check's severity but never raise it. See the [settings reference](https://github.com/Up-Coast/coast-standards/blob/main/docs/options.md).
- **`--owner`, `--product` and `--org`** put names into every refusal message and the `CLAUDE.md` block.
- **The rule count reports switched-off rules.** A rule whose checks are all switched off is no longer counted as enforced, for example "enforced by a check 24 of 74 (3 switched off)".

### Changed

- **Everything installs under `.coast/`.** The checks moved from `Scripts/` to `.coast/checks/`, and the Claude Code session hook to `.coast/hooks/claude-hook.py`. This avoids a clash with an existing `scripts/` folder on a Mac.

### Upgrading

Re-run `adopt.py <project>`. It moves the files, removes the old copies, and updates `CLAUDE.md`, `.claude/settings.json` and the git hooks.

## 1.0.0 — 2026-09-07

The first public release, under the Coast Standards License. The code is source-available: you may use and share it unchanged, but not resell it or build products from it. See [LICENSE.md](https://github.com/Up-Coast/coast-standards/blob/main/LICENSE.md).

### Added

- **Rules** for iOS, macOS, Android, React Native, Web and Python backends, plus rules for AI features. Each rule names the check that enforces it.
- **Checks:** the rules scanner, doc-comment check, module-layering check, type-size warning, blocking-call check, duplicate-code check (jscpd 5.1.2), secret scan, and linter configs.
- **Git hooks:** `pre-commit`, `commit-msg` and `pre-push`.
- **Claude Code session hooks** that refuse edits to the check files, infrastructure commands, `--no-verify` and force pushes, and that scan every edited file.
- **The installer, `adopt.py`,** which installs everything with one command and updates in place. It records existing problems as baselines with a 90-day deadline, and can download a release itself with `--release <version>` or `--release latest`.
