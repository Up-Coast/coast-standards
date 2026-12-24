# Coast Engineering Standards Enforcement — Developer Guide

*Last updated: 2026-12-24*

The technical reference for developers who adopt or maintain the enforcement layer: the scanner, the hooks and the installer. The current release number is in the root `CHECKS-VERSION`. The design and build plan are in [README.md](README.md).

For installing the standards into a product, start with the public docs in [docs/](../docs/README.md). Every installer flag and settings key is listed in [docs/options.md](../docs/options.md).

## Contents

1. [What it is](#1-what-it-is)
2. [Concepts](#2-concepts)
3. [Quick start](#3-quick-start)
4. [The rule documents and the check tag](#4-the-rule-documents-and-the-check-tag)
5. [The scanner — `check_rules.py`](#5-the-scanner-check_rulespy)
6. [The doc-comment check — `check_doc_comments.py`](#6-the-doc-comment-check-check_doc_commentspy)
7. [The verifier — `verify_rules.py`](#7-the-verifier-verify_rulespy)
8. [The git hooks](#8-the-git-hooks)
9. [The Claude Code session hooks](#9-the-claude-code-session-hooks)
10. [The installer — `adopt.py`](#10-the-installer-adoptpy)
11. [The linter configs](#11-the-linter-configs)
12. [Versioning](#12-versioning)
13. [Troubleshooting](#13-troubleshooting)
14. [Extending](#14-extending)
15. [Tests](#15-tests)
16. [Limits, stated plainly](#16-limits-stated-plainly)

---

## 1. What it is

Every rule in `rules/` names the check that enforces it. The enforcement layer runs those checks in any git repository.

| Part | File | What it does |
|---|---|---|
| Scanner | `check_rules.py` | Runs regex patterns over added lines, scoped by file type. |
| Doc-comment check | `check_doc_comments.py` | Finds public declarations with no doc comment. |
| Verifier | `verify_rules.py` | Confirms every rule names a real check, and prints "enforced by a check N of M". |
| Linter configs | `lint/` | Linter settings with the rules the documents cite switched on. |
| Git hooks | `hooks/` | `pre-commit`, `commit-msg`, `pre-push`. |
| Session hooks | `hooks/claude-hook.py` | Claude Code hooks that refuse actions an agent must not take. |
| Installer | `adopt.py` | Installs everything into a project, and writes baselines so existing code can adopt. |
| Adoption measurement | `adoption_review.py` | Measures a project as it is for the installer preview: runs the shipped checks from the release, writes nothing (§10.4). |
| Finish-time check | `own_checks.py` | Checks the files an agent changed when it ends its turn (§8.8). |
| The whole set, once | `full_check.py` | Runs every pre-push step once per set of commits and records the result (§8.8). |
| Red main and the nightly deploy | `nightly.py` | Hands a red default branch to a fixer agent; checks and deploys each night (§8.8). |
| Run records | `runs.py` | Keeps one line per whole run on a branch of its own, and prints the report (§8.8). |
| Xcode Cloud hours | `xcode_cloud.py` | Reads the team's Xcode Cloud build time from the App Store Connect API (§8.8). |
| Xcode test selection | `xcode_graph.py` | Reads `project.pbxproj`, the shared scheme and its test plan; names the test targets a change reaches and counts the tests a run executed (§8.3). |
| Xcode test destination | `xcode_destination.py` | Chooses the simulator the tests run on, from a local choice or automatically, and holds one test run per simulator (§8.3). |
| CI templates | `ci/` | `main-check.yml`, `ci_post_clone.sh` and `nightly.launchd.plist.example` (§8.9). |

It is Python 3 (standard library only) and POSIX `sh`. It also needs the platform's toolchain and `jscpd`. The checks use no network and no AI model, with these exceptions: `adopt.py --release` and the self-update download releases, `runs.py` pushes the run records branch, `xcode_cloud.py` calls the App Store Connect API, and `nightly.py fix` starts the agent in `fixer.command`.

---

## 2. Concepts

| Term | Meaning |
|---|---|
| **Rule** | A bold bullet or a leaf prose section in a rule document, ending in a `[…; check: …]` tag. |
| **Check tag** | The last square bracket in a rule that contains `check:` (§4). |
| **Bin** | How a rule is enforced: `machine`, `partly`, `advisory`, `review`, `process`, or `open` (a gap). Only `machine` counts in the number. |
| **Signature** | One row in `rules_signatures.json`: an id, a severity, the path classes it covers, a message, and a regex per platform. |
| **Path class** | A named set of globs in `paths.json`, such as `theme`, `ui`, `tests`, `governing`. |
| **Severity** | `block` fails on any hit. `ratchet` fails if the count rises. `advisory` only prints. |
| **Ratchet** | A count of existing problems that may only go down. |
| **Baseline** | The committed count for a ratchet, with a deadline. |
| **Seat** | One check in the pre-push hook: `build`, `tests`, `lint`, `format`, `rules-scan`, `doc-comments`, `jscpd`, `own-checks`, `gh-ruleset`. |
| **Battery** | Every seat of the pre-push hook together: the whole set of checks. |
| **Run record** | One JSON line per run of the whole battery, kept on the `runs.branch` branch (§8.8). |
| **Scope** | What a push changed: `none` (prose only), `files` (code), or `all` (the checks themselves). |
| **Governing file** | A file that defines the checks. The installer replaces it, and agents may not edit it. |
| **Seed** | A file the installer writes once; the builder controls it afterwards. |
| **Exception** | A person's entry in `.coast-eng-standards/rules-exceptions.json` that excuses a signature on a path, or a seat until a date. |
| **The number** | "Rules enforced by a check N of M", shown in `CLAUDE.md`, the verifier output, the session-start context and Coast's Rules tab. |

The number's wording lives in `enforcement/checks/vocabulary.json`. To rename it, change `label`, add the old wording to `retired`, and run the tests. `test_vocabulary.py` lists every page still using the old wording.

---

## 3. Quick start

### 3.1 Requirements

| Platform | Needs |
|---|---|
| all | `python3` 3.10+, `git`, `jscpd` 5.1.2 (`npm install -g jscpd@5.1.2`); `gh` optional |
| ios, macos | Xcode command line tools, `swiftlint`, `swift-format` |
| android | a Gradle wrapper, `ktlint`; detekt through the Gradle plugin |
| react-native, web | `node`, `npm`; `typescript`, `eslint`, `prettier` in `node_modules` |
| python | `ruff`, `mypy`, `pytest` (or unittest) |

Pinned versions are in [TOOLCHAIN.md](TOOLCHAIN.md).

### 3.2 Adopt a project

1. Preview the changes (nothing is written):

   ```bash
   python3 enforcement/adopt.py /path/to/project --platform ios --dry-run
   ```

2. Run it. Leave out `--platform` if the manifest makes it obvious (§10.2). Add `--yes` to skip the on/off questions.

   ```bash
   python3 enforcement/adopt.py /path/to/project --platform ios
   ```

3. Review and stage only the installation changes. Follow the approved branch and push instructions. The default branch uses the configured check schedule.

A first adoption:

1. Copies the checks to `.coast-eng-standards/checks/`, the numbered rules and license to `.coast-eng-standards/rules/`, and the git hooks to `.githooks/`.
2. Installs the session hook and its keys in `.claude/settings.json`.
3. Writes `.coast-eng-standards/config.json` and `.coast-eng-standards/layout.sh`.
4. Writes linter configs and `docs/domain-rules.md` if missing.
5. Records the theme file in `.coast-eng-standards/paths.json`.
6. Measures existing problems and writes `.coast-eng-standards/ratchet-baseline.json`, with a deadline `ratchet_days` (default 90) away.
7. Reports how many duplicated blocks the tree has outside tests (the push refuses every one), and removes a `.coast-eng-standards/jscpd-baseline.json` an earlier release wrote.
8. Rewrites the marked block in `CLAUDE.md`.
9. Sets `core.hooksPath` to `.githooks`, remembering any previous hooks path.
10. Scans tracked files for secrets, and exits 1 if it finds any.

The scanner starts from the adoption commit. Older problems are counted in the baselines.

### 3.3 Take a newer version

```bash
python3 <copy>/enforcement/adopt.py /path/to/project --release 1.1.0    # or: latest
```

A re-run replaces governing files, keeps seeds you edited, lowers baselines whose count fell, and changes nothing otherwise.

| Flag | Use |
|---|---|
| `--measure-tools [format,lint]` | Re-measure the tool baselines (a list without `build` skips the build). |
| `--lower-baselines` | Lower ratchet counts that fell. Installs nothing; an agent may run it. |

### 3.4 Run the checks by hand

From the project root:

```bash
python3 .coast-eng-standards/checks/check_rules.py --tree --platform ios
python3 .coast-eng-standards/checks/check_rules.py --staged --platform ios
python3 .coast-eng-standards/checks/check_rules.py origin/main HEAD --platform ios
python3 .coast-eng-standards/checks/check_rules.py --files Sources/App/HomeView.swift --platform ios
sh .githooks/pre-push --seat lint
sh .githooks/pre-push --seat build,tests
```

The number, from the standards repo, with the project's switches:

```bash
python3 enforcement/checks/verify_rules.py --document /path/to/project/docs/domain-rules.md --platform ios --config /path/to/project/.coast-eng-standards/config.json
```

---

## 4. The rule documents and the check tag

The installer maintains the numbered guides alongside the other governed files. It renders relative imports for the priority and platform documents from the context file’s directory. Paths with spaces appear as explicit read instructions. It generates a task index from each guide’s “Read this when” line. Source links use the release tag or the checkout commit. Session start checks the local files against the installation manifest and reports missing inputs.

### 4.1 What is a rule

- **A column-0 bullet that opens in bold**, such as `- **L-1 — No hardcoded user-facing text** … [check: …]`. The id is the leading `PREFIX-n` in the bold, or else a slug of the title. Indented lines belong to it; a blank or unindented line ends it.
- **A leaf prose section**: a heading with no bullet rules and no sub-headings. If it has several tags, the last one counts.

The H1 and any "Sources" section are not rules.

### 4.2 The tag grammar

```
[Coast Engineering Standards; check: scan:ui-string-literal]
[Swift practice; check: swiftlint:force_unwrapping, swiftlint:force_try]
[SRP; check: advisory:type-size, review]
```

| Reference | Meaning | Bin |
|---|---|---|
| `scan:<id>` | a `block` signature | machine |
| `ratchet:<id>` | a `ratchet` signature | machine |
| `advisory:<id>` | a signature that never fails | advisory |
| `<linter>:<rule>` | a rule the shipped config enables, such as `swiftlint:force_unwrapping`, `eslint:react-hooks/rules-of-hooks`, `detekt:UnsafeCallOnNullableType`, `androidlint:HardcodedText`, `tsc:strict`, `ruff:E501`, `mypy:strict` | machine |
| `<linter>` | a whole linter: `prettier`, `ktlint`, `swiftformat` | machine |
| `tool:<name>` | a tool the pre-push hook runs: `tool:jscpd`, `tool:gh-ruleset` and `tool:warnings-as-errors` | machine |
| `session:<id>` | a Claude Code or git hook, such as `session:chained-cd` | machine |
| `review` | a reviewer judges it | review |
| `process` | the pipeline or a person enforces it | process |
| `context` | explains a rule; not counted, and cannot be combined | — |

A rule whose references are all machine checks is `machine`. A machine check combined with `review`, `process` or `advisory` is `partly`.

### 4.3 How a reference resolves

| Reference | Present when |
|---|---|
| `scan`, `ratchet`, `advisory` | The id is in the signatures for **every** platform the document covers, with the claimed severity. |
| `<linter>:<rule>` | `battery.json` lists the linter, its config exists, and the config **names** the rule. Linter defaults do not count. |
| `tool:<name>` | The manifest's runner file mentions the tool. |
| `session:<id>` | A session-hook file in the manifest mentions the id. |

A signature that no rule names is also a gap. A passing verifier confirms that the references resolve. It does not run the referenced tools. Compare the check logs and test results before reporting coverage.

The verifier resolves references against the shipped signatures before applying the project’s switches and severity settings. A group with both blocking and disabled or advisory members counts as partly enforced. If every active member is advisory, the group counts as advisory.

### 4.4 Which documents apply to which platform

`battery.json` lists each document's platforms. `rules/0x-*.md` apply to all (04 and 05 to app platforms only). `rules/platform/domain-rules-<p>.md` applies to its platform. `rules/platform/ai-features.md` applies to all. A project carries its platform document as `docs/domain-rules.md`, and its number comes from that file.

---

## 5. The scanner: `check_rules.py`

### 5.1 Modes

```
check_rules.py <base> <head> --platform <p>     lines added between two commits
check_rules.py <base> WORKTREE --platform <p>   tracked changes since base + untracked files
check_rules.py --staged --platform <p>          the index (pre-commit); no ratchets
check_rules.py --files a b c --platform <p>     whole files; every line counts as added
check_rules.py --tree --platform <p>            tree-scope signatures and ratchets only
check_rules.py --ratchet <id> --count <n>       judge a tool's count (§5.5)
check_rules.py --ratchet <id> --log <log> [--measured <listing>]
                                                count a tool's log and judge it
check_rules.py --measure <id> --log <log>       print MEASURE / MEASURE-FILE lines
check_rules.py --has-baseline <id> [--per-file] exit 0 if the baseline has an entry
```

| Option | What it does |
|---|---|
| `--only id[,id]` | Runs only these signatures (used by the secret scan). |
| `--paths-override <file>` | The project's path-class file; default `.coast-eng-standards/paths.json`. |
| `COAST_STANDARDS_PLATFORM` | Sets the platform instead of `--platform`. |

Run it from the repository root. It applies the project's config on every run, and refuses a config that raises a severity.

Only `--tree` counts ratchets. This includes added-line built-ins when the project sets their severity to `ratchet`. The module and route checks apply the same severity settings and preserve the specific diagnosis for each finding.

- Renames are detected, so a `git mv` adds nothing.
- A new file named like a secret (`.env`, `.p12`, `.sqlite`, `.jks`, …) hits `secret-file` without its content being read.
- Built-ins read the file version the diff saw, so partial staging cannot hide a hit.
- A diff that touches only governing or git files passes.

**Which files are the project's.** The whole tree is the files git lists: tracked files, plus new files that git does not ignore. The scanner, the module check, the unreached-view check and `check_doc_comments.py --all` all read that one list (`check_rules.project_files`). Build output and dependency checkouts that `.gitignore` names are never read, whatever their folder is called. Files inside a git submodule are not in the list. In a folder that is not a git repository, a check run by hand reads every file outside a fixed list of build and dependency folder names.

### 5.2 Output

```
FAIL <check> <path>:<line>:<id>: <words> [<rule>]
ADVISORY <check> <path>:<line>:<id>: <words> [<rule>]
OK ratchet <id>: <n> in the tree, equal to the baseline; deadline <date> [<rule>]
PASS rules
{"result": "pass", "advisories": 0}
```

Exit 0 on pass, 1 on any `FAIL`. The last line is a JSON summary. Hooks, CI and Coast parse the `FAIL` line, so keep its format stable.

### 5.3 The signature table: `rules_signatures.json`

Shared fields sit on the row. Each platform the signature runs on has an entry under `platforms` with its own globs, regex and any overrides.

```json
{
  "signatures": [
    {
      "id": "money-float",
      "rule": "PAY-1",
      "severity": "advisory",
      "scope": "added",
      "applies_to": ["*"],
      "excludes": ["tests", "docs"],
      "words": "a money field typed as binary floating point — money is a decimal",
      "platforms": {
        "ios": {
          "files": ["**/*.swift"],
          "pattern": "(price|amount|total)\\w*\\s*:\\s*(Double|Float)\\b"
        },
        "python": {
          "rule": "DATA-3",
          "files": ["**/*.py"],
          "pattern": "(price|amount|total)\\w*\\s*:\\s*float\\b"
        }
      }
    }
  ]
}
```

`check_rules.flatten_signatures` merges each platform entry over the row. A platform value equal to the row's is refused by `test_check_rules.py`.

| Field | Required | Meaning |
|---|---|---|
| `id` | yes | The name a `scan:<id>` tag uses. |
| `rule` | yes | The rule id printed on each hit; a platform may override it. |
| `severity` | yes | `block`, `ratchet` or `advisory`. |
| `scope` | yes | `added` (added lines) or `tree` (every file, at push). |
| `applies_to` | for regex | Path classes it runs on; `["*"]` for all. |
| `excludes` | no | Path classes it skips. |
| `kind` | no | `builtin` for a check written in code (§5.4). |
| `group` | no | A label grouping related ids. |
| `once` | no | `true` to report a file once, not per line. |
| `outside_strings` | no | `true` to match only code: the text inside quoted literals is blanked first, so a sample file a test writes out as a string is not read as code. |
| `words` | yes | The message: what is wrong and where it belongs. |
| `files` | no | Platform file globs that narrow it. |
| `files_excluded` | no | Platform file globs it skips. |
| `pattern` | for regex | A Python `re` pattern matched per line. |
| `paired` | no | A second pattern that must match in the same window of lines. |

Each signature needs fixtures in `checks/tests/plants/<platform>/`: `<id>.fail.<ext>` must hit and `<id>.pass.<ext>` must not.

### 5.4 Built-ins

| Built-in | Module | Finds |
|---|---|---|
| `ui-string-literal` | `literals.py` | User-facing text written inline (Swift, Kotlin/XML, TSX/JSX, Python). |
| `unfinished-function` | `deferred_work.py` | Empty named bodies, placeholders and mismatches between a documented deferral and its explicit return value (MOD-14). |
| `doc-comments` | `check_doc_comments.py` | Public declarations with no doc comment (§6). |
| `import-matrix` | `import_matrix.py` | Imports between modules: only through a module's front door, never one implementation from another, no cycles (web, React Native, Python), nothing imports the app, shared modules never import a feature. Public Next.js server entries need a side-effect import of `server-only`. Kinds come from conventions or `.coast-eng-standards/module-kinds.json`. |
| `no-modules` | `import_matrix.py` | `advisory`: the project has no feature module. Printed on every push; never a refusal. |
| `blocking-call` (python) | `async_blocking.py` | Blocking calls inside `async def`. |
| `test-criterion-tag` | `test_criteria.py` | Tests with no `AC-<n>` or "criterion" in the name, the three lines above, or the first body line. |
| `type-size` | `type_size.py` | Types over 300 lines or files over 400 (advisory). |
| `view-model-in-presentation` (ios, macos) | `view_model_ownership.py` | An observable view model built inside a `.sheet`, `.fullScreenCover`, `.popover`, `.navigationDestination` or `NavigationLink`. |
| `view-model-in-let` (ios, macos) | `view_model_ownership.py` | A SwiftUI view that builds its own observable view model into a `let` or plain `var` instead of `@State`. |
| `unreached-view` | `unreached_views.py` | Public views or components no route constructs. Web routes and module checks share import resolution. Type-only statements count for module dependencies only. Previews, galleries and tests do not count as routes. A `not-mounted-yet: <task>` comment above the declaration passes. |
| `secret-file` | `check_rules.py` | New, renamed or copied files named like secrets. |
| `plaintext-http` | `check_rules.py` | `http://` URLs, `usesCleartextTraffic="true"`, and `NSAllowsArbitraryLoads` set to `<true/>`. |
| `exported-component` (android) | `check_rules.py` | Manifest components exported with no permission and no LAUNCHER category. |

Added-scope built-ins read the whole file. Most report only added lines. `unfinished-function` checks affected declarations, including a deletion inside a body. It reports the declaration line. [Project documentation](../docs/project-documentation.md#identify-deferred-work) uses the same reader on current sources.

### 5.5 Ratchets and baselines

`.coast-eng-standards/ratchet-baseline.json`:

```json
{
  "baselines": [
    {"id": "spacing-literal", "count": 839, "deadline": "2026-12-03",
     "written": "2026-09-04", "by": "the builder", "moves": []},
    {"id": "build-warnings",  "count": 22,  "deadline": "2026-12-03",
     "written": "2026-09-04", "by": "the builder", "moves": []}
  ]
}
```

| | Scanner ratchets | Tool ratchets |
|---|---|---|
| Ids | `spacing-literal`, `inline-comment`, `pii-in-log` | `build-warnings`, `format-findings`, `lint-findings`, `tests-missing` |
| Count rises | fails | fails |
| Count falls | fails until the baseline is lowered in the same commit | passes with a note |
| No entry | baseline is 0 | the check runs strict |

**Per-file map.** `adopt.py --measure-tools` also stores per-file counts for tool ratchets. A scoped push then judges only the changed files, and a rise names the file. Without the map, the check runs on the whole tree and prints the command to add it.

**Deadlines.**

- After the deadline, the ratchet blocks any count above zero.
- An entry with no `deadline` is refused.
- Lowering a count never moves the deadline.
- Only a person moves a deadline, recorded under `moves`.
- Nothing raises a count.

### 5.6 Path classes: `paths.json` and `.coast-eng-standards/paths.json`

Each platform has `extensions` (source file types), `order` (which class wins) and `classes` (name → globs). A file belongs to the first matching class in `order`.

Shipped classes: `git`, `governing`, `plans`, `generated`, `schema`, `theme`, `ui_lib`, `strings`, `manifest`, `docs`, `design_bundle`, `tests`, `gallery`, `ui`, `config_home`. Anything else is product source.

- `gallery` holds previews and component catalogues. They are not routes, and the string-literal check ignores them.
- `strings` is the only allowed home for string catalogs (`one-catalog-per-locale`).

A project overrides classes in `.coast-eng-standards/paths.json`. A named class replaces the shipped globs for that class:

```json
{
  "platforms": {
    "ios": {
      "classes": {
        "theme": ["App/DesignSystem/Theme.swift"],
        "ui_lib": ["App/DesignSystem/**"],
        "plans": ["plans/**", "docs/handoff/**"]
      }
    }
  }
}
```

The installer writes it first when it finds a theme file outside the default path. After that it is governing. A later run changes it only when the theme file it names no longer exists: it then records the theme's new location in `theme`, and in `ui_lib` if that still holds the folder the installer wrote, and keeps every other entry.

### 5.7 Exceptions

`.coast-eng-standards/rules-exceptions.json` excuses one signature on one path (exact path or `dir/**`):

```json
{
  "exceptions": [
    {"id": "secret-literal", "path": "Tests/AuthTests/FixtureKeys.swift",
     "reason": "a fake sk-ant key read by the code under test",
     "who": "the builder", "when": "2026-09-04"}
  ]
}
```

The file is governing, so agents cannot write it. It also holds seat exceptions (§8.6). Coast projects also honour `approved_native_deviations` in `plans/<feature>/proof.json`.

---

## 6. The doc-comment check: `check_doc_comments.py`

```
check_doc_comments.py --files a b c --platform <p>   named files
check_doc_comments.py --all --platform <p>           the whole tree
```

It prints `FAIL doc-comments <path>:<line>:<name>: …` for each undocumented public declaration.

| Language | Public | Doc comment |
|---|---|---|
| Swift | `public`/`open`, and members of public extensions, protocols and enums; extensions fold into their type per module | `///` or `/** */` |
| Kotlin / Java | Kotlin by default; Java when declared, plus interface members | `/** */` |
| TypeScript | exports, and non-private members of exported classes and interfaces | `/** */` directly above; decorators and `//` may sit between, a blank line may not |
| Python | PEP 257 public functions, classes, methods and `__init__` (read with `ast`); `@overload` and property setters are exempt | a docstring |

A Python file that does not parse reports nothing. The scanner also runs this as the `doc-comments` built-in on added lines. The pre-push hook prints the whole-tree count as advisory. `--all` reads the files git lists (§5.1), outside hidden folders.

---

## 7. The verifier: `verify_rules.py`

```
verify_rules.py                                   the whole corpus, from the standards repo root
verify_rules.py --summary                         per-document lines and totals
verify_rules.py --document <file> --platform <p>  one project's copy (repeatable)
verify_rules.py --json                            machine-readable report
verify_rules.py --baseline <file>                 pass only while the gap count equals the file's
verify_rules.py --config <file>                   apply a project's switches
```

It prints a line per document, a `FAIL verify-rules` line per gap, and totals, and exits 1 on any gap. The standards repo's pre-commit hook runs it against `checks/verify-baseline.json` (0 gaps), then runs the test suite.

The verifier and `battery.json` are not installed into projects. The installer runs the verifier at adoption to write the number into `CLAUDE.md`.

---

## 8. The git hooks

The three hooks are POSIX `sh` in `.githooks/`. Each one:

- reads `.coast-eng-standards/layout.sh` and the config (a switched-off check prints `gate: <name> OFF (config)`);
- prints refusals as `FAIL` lines on stderr;
- clears git's `GIT_DIR` variables and sets `PYTHONDONTWRITEBYTECODE=1`.

### 8.1 `pre-commit`

Runs the scanner on the staged changes, including the doc-comment check. Takes seconds.

### 8.2 `commit-msg`

Refuses a missing subject, or one over 100 characters.

Git's own merge and revert messages are exempt, and the hook prints a `gate:` line saying so.

### 8.3 `pre-push`: the battery

First, `scope.py` decides the scope from the pushed ranges and prints `gate: scope <kind> — <reason>`:

| Scope | When | What runs |
|---|---|---|
| `none` | Only docs, plans, design, generated, git or prose files changed. | The diff scan, `gh-ruleset`, and the project's own hooks. |
| `files` | Code changed. | `lint` and `format` on changed files; `build` and `tests` on the affected targets and their dependants; everything else whole. |
| `all` | Governing or manifest files changed, a code file has no target, `--measure` was passed, or `COAST_STANDARDS_SCOPE=all` is set. | Everything. |

Affected targets come from `swift package describe`, Gradle `project(':x')` edges, npm workspaces (with `--findRelatedTests` / `vitest related` for jest or vitest), or Python imports. If Swift is missing, the rules scan still runs. Build and test steps still require their tools and run without target filtering. Xcode builds, `tsc`, `mypy`, `npm run build` and `detekt` always run whole.

Then the checks run in this order, and any failure stops the push:

| Check | ios / macos | android | react-native / web | python |
|---|---|---|---|---|
| `build` | `swift build -Xswiftc -warnings-as-errors`, or `xcodebuild build` with `SWIFT_TREAT_WARNINGS_AS_ERRORS=YES` (or the warnings ratchet) | requires `allWarningsAsErrors`; `gradlew build test lint` | requires `strict: true`; `tsc --noEmit`; `npm run build` if present | — |
| `tests` | `swift test`, or `xcodebuild test` on the chosen simulator (`xcode_destination.py`); or the `tests-missing` ratchet | part of `build` | `npm test` | `pytest -q` with `PYTHONWARNINGS=error` |
| `lint` | `swiftlint --strict` (or ratchet) | `gradlew detekt` | `eslint . --max-warnings 0` | `ruff check .`, `mypy .` |
| `format` | `swift-format lint --strict` (or ratchet) | `ktlint` | `prettier --check .` | `ruff format --check .` |
| `rules-scan` | the scanner on the pushed lines, then `--tree` once | same | same | same |
| `doc-comments` | whole-tree count, advisory | same | same | same |
| `jscpd` | `jscpd . --min-tokens 50` (any clone refuses; test paths are ignored) | same | same | same |
| `gh-ruleset` | read-only `gh api` check that the default branch has an active ruleset with `pull_request`, `deletion`, `non_fast_forward` and no bypass actors. Zero required approvals and zero required hosted checks are valid. If the API hides required details, the hook reports the check as unverified. | same | same | same |

- **No time limit on tests.** A test run is never stopped for taking long. A Ctrl-C on the push stops the run and its helpers.
- **The whole output is kept.** Everything the hook prints also goes to `<git dir>/coast-eng-standards-gate/last-push.log` (in a worktree, that worktree's own git dir). A refused push ends with `gate: REFUSED. What failed:`, the failure lines found in the log (failing tests, type errors, the refusing seat), and the log's path.
- **A retry runs only what failed** (jest and vitest). When the related-tests run fails, the hook writes the failing test files to `<git dir>/coast-eng-standards-gate/failed-tests` with the pushed commit and the remote tip. The next push to the same remote tip, from a descendant of that commit, runs those test files plus the tests that the files changed since then reach, and prints `gate: tests: a retry of <sha> …`. If the remote tip moved or history was rewritten, the full related set runs. A passing run deletes the record.
- A missing tool is a refusal with its install command.
- Xcode uses the scheme in `.coast-eng-standards/xcode-scheme`, or the first one listed. Builds run with `CODE_SIGNING_ALLOWED=NO`.
- **Xcode test selection.** `scope.py --code-to` lists the changed code paths. `xcode_tests_selected` passes them to `xcode_graph.py select --scheme <scheme>`, which writes the `-only-testing:` arguments and prints `xcode_select` (`selected`, `none` or `whole`), the reason, the targets and the notes as shell assignments. The hook prints the reason on a `gate: tests —` line in `--own`, push and `--full` runs. `select` never reads a file name as a link: ownership comes from build phases and synchronized folders, dependencies from `PBXTargetDependency`, linked products, `TestTargetID`, `TEST_TARGET_NAME` and the `import` lines of each target's Swift files. `whole` is the answer for every case the project does not prove. `xcode_graph.py describe [--scheme <name>]` prints what was read.
- **Xcode test destination.** `xcode_tests` evals `xcode_destination.py choose --platform <p> --scheme <scheme>` and prints `tests: destination — <words>`. The explicit choice is `<env_prefix>XCODE_DESTINATION`, else `git config <temp_prefix without its dash>.xcode-destination`; `resolve` validates it against `xcrun simctl list devices available -j` and `xcode_graph.ios_requirements` (deployment target, device family), and a choice that fails exits 1 with `FAIL tests xcode-destination:0:not-usable`. `xcode_destination_how` is `explicit`, `automatic`, `guess` (the list could not be read), `mac` (no compatible simulator) or `native` (macOS). Only `automatic` and `guess` take the Mac fallback after "Unable to find a device". With a simulator chosen, `xcode_test_run` wraps `xcodebuild` in `xcode_destination.py locked <UDID> --`, which holds `<tmp>/<temp_prefix>simulator-<UDID>.lock` with `own_checks.take_lock`. The build's destination stays `generic/platform=iOS Simulator`. No code path calls `simctl` with anything but `list`.
- **Did the tests run.** `xcode_tests` passes `-resultBundlePath` and reads the count with `xcode_graph.py ran --bundle`; `swift_tests` pipes the `swift test` output to `xcode_graph.py counted`. `confirm_tests_ran` judges the count: a selected run with no test, or no readable count, prints `gate-no-tests` in `--own` (not judged) and `FAIL tests:` in a push or full run; a whole run with no test fails; a whole run with no readable count passes with `tests: NOT CONFIRMED`.
- **Under `full_checks.where: after-merge`** a push (and a `--seat` run) skips `build` and `tests`, printing `gate: <seat> — NOT RUN in this push (full_checks.where is after-merge); pending until a full run` and two closing `gate: PENDING` lines with the `nightly.py verify` command, and runs the `own-checks` seat last: `own_checks.py --range <base> <tip>` for each pushed range (§8.8).

### 8.4 Running seats by hand

```
sh .githooks/pre-push --seat lint,format        run the named checks
sh .githooks/pre-push --measure build,format    print MEASURE and MEASURE-FILE counts
```

Git never passes these flags. Such runs take no lock and skip previous hooks. With no ref lines piped in, `--seat` compares HEAD to its upstream (or to the empty tree). `--measure` always covers the whole tree.

Three more modes, run by the scripts in §8.8 and never by git:

```
sh .githooks/pre-push --own <listing>
sh .githooks/pre-push --full [--since <sha>] [--retry-tests <listing>] [--seat <names>]
sh .githooks/pre-push --failures <log> [<most>]
```

| Mode | What it runs |
|---|---|
| `--own <listing>` | Format, lint, types and the direct tests on the files listed, against the working tree. No lock, no ref lines, no rules scan, no jscpd, no build. Pieces in `own_checks.off` are skipped. |
| `--full` | Every seat with scope `all`, no lock and no previous hooks. With `--since <sha>`, lint and format read the files changed since that commit and the tests run what those files reach, plus the test files in `--retry-tests`. The build and the type check stay whole. |
| `--failures <log> [<most>]` | Prints the failure lines of any log, as a refused push prints them (40 by default). Needs no project. |

`--own` and `--full` do not stop at a failure. Each seat prints one line when it ends, and `--full` prints each failed jest or vitest test file:

```
gate-time <seat> <seconds> <ok|failed|skipped>
gate-failed-test <path>
```

The exit status is 1 when any seat failed. Their output is not written to `last-push.log`: the calling script keeps it.

### 8.5 One push at a time

Each hook run keeps its temporary lists and reports in a private folder and removes it on exit. A forced kill can leave that folder behind. The shared Git directory holds a push lock with the process ID in a subdirectory. After an hour the hook can reclaim an empty legacy lock or one whose owner has exited. It leaves live owners and unexpected contents alone. After waiting, the hook fetches again and stops quickly if the remote moved ahead of this branch.

### 8.6 Excusing a seat

A person can skip one check until a date in `.coast-eng-standards/rules-exceptions.json`:

```json
{"exceptions": [
  {"seat": "build", "reason": "the build needs env vars this checkout has not got",
   "who": "the builder", "when": "2026-09-05", "until": "2026-09-19"}
]}
```

- `seat` is one of `build`, `tests`, `lint`, `format`, `rules-scan`, `doc-comments`, `jscpd`, `own-checks`, `gh-ruleset`. In `--own`, `format`, `lint` and `tests` excuse those pieces and `build` excuses `types`. `full-run-once` excuses the session hook of that name.
- `until` is required; an entry without it is ignored.
- Every push prints who excused it and why. The check returns the day after `until`.
- `--no-verify` stays forbidden.

### 8.7 A project's own hooks keep running

The installer records the previous hooks path (`core.hooksPath`, or git's hooks directory if it has executable hooks) in `.coast-eng-standards/previous-hooks-path`. Each shipped hook runs the previous hook of the same name after its own checks pass. The installer warns if a `package.json` `prepare` script would reset the path.

### 8.8 The finish-time check, the whole set once, and the nightly run

Where each runs, and the setups, are in [Where the checks run](../docs/where-the-checks-run.md). The settings are in [docs/options.md](../docs/options.md#the-finish-time-check).

**`own_checks.py`**

```
own_checks.py --stop                 the Stop and SubagentStop hook; the event JSON on stdin
own_checks.py --touched              records the file an edit tool touched (PostToolUse); the event JSON on stdin
own_checks.py --range <base> <tip>   the push's own-checks seat
own_checks.py --worktree             uncommitted code, including untracked files, from any editor
own_checks.py --staged               the pre-commit hook's run on the staged code files
own_checks.py --status               the last result in this checkout
```

- `--touched` appends the edited path to `<git dir>/coast-eng-standards-gate/own/<session_id>[.<agent_id>].touched`.
- `--stop` takes the touched files that still exist and that `scope.py` calls code. On Stop it takes the session's and its agents' files; on SubagentStop, that agent's only.
- A fingerprint of the paths and their content hashes is compared with the session's last result. A pass requires matching paths, contents and checkout inputs. It exits 0 at once on a hit. The same failing content exits 2 with the stored lines.
- Otherwise it takes the machine lock and runs `pre-push --own`. `own_checks.seconds` limits its tests, counted from the `gate-tests-start` line the hook prints when they start. Pass: exit 0, and each file’s path and content hash join `<git dir>/coast-eng-standards-gate/own/passed.json` for the current inputs. Fail: exit 2 with the failing pieces and failure lines on stderr. Not judged: exit 0, and stdout says `NOT JUDGED` with the reason and the command that judges the files, so the session stays usable.
- `--range` passes at once when all changed paths and contents at `<tip>` match the cache for the checkout inputs, and otherwise runs `pre-push --own` on them. A failure exits 1 with `FAIL own-checks <tip>:0:<piece>: …`.
- `--range`, `--staged` and `--worktree` exit 0 on a pass, 1 on a failure and 2 when nothing was judged. `--staged` and `--range` print `FAIL <hook> own-checks:0:not-judged: <reason>` and the recovery command. A result that was not judged is never written to `passed.json`.
- A run is not judged when: the tests passed the time limit (`timeout`), the whole run passed `STOP_SECONDS` at a turn's end (`turn-limit`), another run held the lock for the whole limit (`lock-busy`), HUP, INT or TERM reached this run or the battery ended on one (`interrupted`), no pre-push hook was found (`no-hook`), the battery printed `gate-no-tests` (`no-tests`), it printed `gate-unjudged <piece> <reason>` (`unjudged`), or it exited 0 without a `gate-time` line for each of format, lint, types and tests (`incomplete`). The word in brackets is the record's `why`.
- On a signal the run kills the battery's process group, releases the lock and records the result before it exits.
- In `pre-push --own`, `own_skip` prints a skip the hook proved (nothing to judge), and `own_unjudged` prints the `gate-unjudged` line for a piece that had something to judge and could not. A piece with no proven test selection runs the whole suite and prints why.
- Each run discards its temporary input list and successful output. The latest failed or incomplete run with output for each session or command keeps its log in `<git dir>/coast-eng-standards-gate/own/`. Successful retries preserve that log.
- Every run appends `{"date", "session", "files", "result", "failed", "seconds"}` to `<git common dir>/coast-eng-standards-gate/own-checks.jsonl`. `result` is `pass`, `fail`, `cached-pass`, `cached-fail` or `not-judged`; a `not-judged` line also carries `why`.
- The machine lock is the directory `<temp prefix>heavy.lock` in the system temp folder, holding the holder's pid. A lock whose pid is dead is broken. The wait lasts at most `own_checks.seconds` and is not taken from the tests' time.

**`full_check.py`**

```
full_check.py run [--kind main-check|nightly-deploy|local] [--runner TEXT] [--no-record]
full_check.py may-run tests|types
full_check.py status
```

- `run` requires a clean checkout, including non-ignored new files. It rechecks the commit and tree after each invocation. The command must report a completed check. `checkout_verified` marks the new records. Only marked records with results are eligible for reuse. Older records remain available for historical reporting.
- A result of `(1, None)` means verification could not complete. Only `(0, None)` indicates a cached pass. The runner selects the newest eligible record whose commit is HEAD or an ancestor of it.

| Newest record | What runs |
|---|---|
| HEAD, passed | Nothing. Nothing is recorded. |
| HEAD, failed | `pre-push --full --since <HEAD> --retry-tests <its failed test files>` |
| An ancestor | `pre-push --full --since <ancestor> --retry-tests <its failed test files>` |
| None | `pre-push --full` |

- The `gate-time` and `gate-failed-test` lines become the record. The whole output is echoed and kept in `<git dir>/coast-eng-standards-gate/last-full.log`.
- `may-run` is what the `full-run-once` session hook asks. Exit 0 allows the run and marks it in `<git common dir>/coast-eng-standards-gate/whole-runs.jsonl`. Exit 2 refuses, with what to run instead, when a record or a mark shows a whole run of that kind on HEAD or an ancestor, or when `full_checks.where` is `after-merge` and the records branch exists.
- `status` prints the newest covering record and what the next run would take.

**`nightly.py`**

```
nightly.py check  [--runner TEXT]
nightly.py fix    [--runner TEXT]
nightly.py deploy [--runner TEXT]
nightly.py schedule --print launchd|cron|systemd
nightly.py red [--pending]
nightly.py verify [--runner TEXT]
nightly.py pending
```

| Command | What it does |
|---|---|
| `check` | `full_check.py run --kind main-check`. Exits 1 when red. |
| `fix` | Needs a clean checkout on the default branch. Pulls, then hands the newest red record for HEAD to `fixer.command`, with the failure lines and the fixing rules as its last argument. Checks again after each attempt, up to `fixer.attempts`. Sends `notify.command` one line when it stays red. |
| `deploy` | Stops when `deploy.nightly` is false. Needs a clean checkout on the default branch. Pulls; stops when a deployed record already covers HEAD. Runs the whole set once, optionally fixes a failure, verifies the clean default branch still points at the checked commit locally and on the remote when configured, then runs `deploy.command` through `sh -c`, with its output in `<git dir>/coast-eng-standards-gate/last-deploy.log`. When the command fails, hands `fixer.command` the command, its exit status, the last lines of that log and the deploy fixing rules, then starts the run again, up to `fixer.attempts` times. Every way it does not deploy sends `notify.command` one line. |
| `schedule --print` | Prints a launchd agent, a crontab line or systemd units that run `nightly.py deploy` at `deploy.time`. It installs nothing. |
| `verify` | The check before a deploy, by hand, with no scheduler and no runner. Needs a clean checkout on the default branch at the remote default branch's exact commit (`not_ready`, then `release_problem`); it never pulls. Runs `full_check.run(kind="local")`, which reuses a passing record for the same commit, then calls `release_problem` again. Prints `verify: VERIFIED <full sha>` and `deploy.command`; never runs it. Exit 0 verified, 1 a check failed or reported nothing, 2 the checkout was not ready or the commit moved. |
| `pending` | One line when `full_checks.where` is `after-merge` and no passing record with `checkout_verified` is for the default branch's exact commit: what is on record, and the `verify` command. A red record prints nothing here; `red` reports it. |
| `red --pending` | The red line and the pending line from one fetch of the records. The session start runs this. |
| `red` | One line when the newest record for the remote's default branch is red; nothing when green. The `rules-at-start` hook prints it. |

**`runs.py`**

```
runs.py record --json '<object>' [--no-push]
runs.py report [--last N] [--kind main-check|nightly-deploy|local] [--json] [--offline]
```

- A record is one JSON line; its fields are listed in [Run records](../docs/options.md#run-records).
- `record` appends to `<git common dir>/coast-eng-standards-gate/runs.jsonl`, then writes the `runs.branch` branch with git plumbing (`hash-object`, `mktree`, `commit-tree`, push). It never checks the branch out. A failed push is one line and exit 0; the local line goes out with the next record.
- The branch is an orphan holding only `runs.jsonl`, so a record never starts a check.
- `report` prints the first-try pass rate, the failed checks, the median and worst seconds per seat over the last `--last` runs (10 by default), and the hours per runner this month with the month-end pace. A runner named `xcode-cloud` is compared with 25 free hours.

**`xcode_cloud.py`**

```
xcode_cloud.py hours [--month YYYY-MM] [--json]
xcode_cloud.py record [--no-push]   this repository's finished Xcode Cloud builds into the run records
```

- Reads every Xcode Cloud product of the team, then each product's build runs (`GET /v1/ciProducts`, `GET /v1/ciProducts/{id}/buildRuns`), and adds the time from each run's `startedDate` to its `finishedDate`.
- Prints the hours per product, the total, and the month-end pace against 25 free hours. Exits 3 when on pace to pass them, 1 when no key is set up or the API does not answer.
- The key: `ASC_ISSUER_ID`, `ASC_KEY_ID` and `ASC_KEY_FILE`, else `xcode_cloud.issuer_id`, `key_id` and `key_file` in the config. The token is signed with the `openssl` command.

### 8.9 The CI templates

`adopt.py --ci` installs one template. It never overwrites a copy the project changed.

| Template | Installed as | What it does |
|---|---|---|
| `ci/main-check.yml` | `.github/workflows/coast-eng-standards-main-check.yml` (web, React Native, Android, Python) | Check the default branch on a self-hosted runner. No hosted fallback or model call. |
| `ci/ci_post_clone.sh` | `ci_scripts/ci_post_clone.sh` (iOS, macOS) | Installs SwiftLint, swift-format and jscpd when missing, then runs `pre-push --seat lint,format,rules-scan,jscpd` over the whole tree. Xcode Cloud's own Build and Test actions do the rest. |
| `ci/nightly.launchd.plist.example` | Not installed | The launchd agent `nightly.py schedule --print launchd` fills in, with its placeholders. |

---

## 9. The Claude Code session hooks

The hooks are wired in the `hooks`, `disableAllHooks` and `permissions.deny` keys of `.claude/settings.json`. The entry point is `.coast-eng-standards/hooks/claude-hook.py <hook-id>`. It refuses by exiting 2 with the reason on stderr. A hook in `session_hooks.off` exits 0 with a note.

Behaviour follows Anthropic's hooks reference (https://code.claude.com/docs/en/hooks).

| Hook id | Event | Refuses |
|---|---|---|
| `governing-edit` | PreToolUse (edit tools) | editing a governing file, `.claude/settings.json` or `.claude/settings.local.json` |
| `chained-cd` | PreToolUse (Bash) | `cd` followed by another command |
| `infra-command` | PreToolUse (Bash) | mutating infrastructure commands (below) |
| `no-verify` | PreToolUse (Bash) | `--no-verify`, `git commit -n`, `-c core.hooksPath=` |
| `force-push` | PreToolUse (Bash) | `git push` with `--force`, `-f`, `--force-with-lease`, `--force-if-includes`, or `+refspec` |
| `scan-at-commit` | PreToolUse (Bash) | a commit whose staged scan fails |
| `scan-on-edit` | PostToolUse (edit tools) | nothing; shows the scanner's findings to the model |
| `unpushed-at-stop` | Stop | ending a turn with uncommitted source changes, or the first turn after a commit that is not on the remote's default branch (a pushed work branch does not count; later turns get a note until the next commit) |
| `own-checks-at-stop` | PostToolUse (edit tools), Stop, SubagentStop | ending a turn while format, lint, types or the direct tests fail on the files this session (or this agent) changed. PostToolUse only records the file. Runs `own_checks.py` (§8.8). It does not pass on `stop_hook_active`. |
| `full-run-once` | PreToolUse (Bash) | a whole test run or whole type check that `full_check.py may-run` refuses (§8.8). Without `full_check.py` it passes. |
| `deploy-needs-ask` | UserPromptSubmit, PreToolUse (Bash) | Recognized deployment commands need a direct request or an exact `deploy.test_commands` entry. A positive decision stores a digest of deployment settings under `<git dir>/coast-eng-standards-gate/deploy-requests/<session digest>`. The next prompt clears it. |
| `rules-at-start` | SessionStart | nothing; first runs `self_update.py` when `auto_update` is on, then prints the platform, ratchet counts and what will be refused, and the `nightly.py red --pending` lines: the default branch red on record, or full checks pending on it with the `verify` command |

**`rules-at-start` and the self-update.** `rules-at-start` calls `update(root)` in `checks/self_update.py` before it reads the rules. On a clean branch the updater uses the installer’s internal `--report-changes` output to verify file contents and deletions before staging. It leaves unexpected changes for review. The update runs inside the startup hook because the hooks of one event run in parallel, so a separate hook could not finish before the rules are read. Its timeout in `claude-settings.json` is 600 seconds, because an update runs the installer. What the update does, step by step, is in [Automatic updates](../docs/options.md#automatic-updates). `checks/releases.py` is the one reader of published versions, shared with `adopt.py --release`.

**`infra-command`** refuses `fly`/`flyctl`, `wrangler`, `cloudflared`, `terraform`/`tofu`, `pulumi`, `doctl`, `aws`, `gcloud`, `az` and `nsupdate`, unless the command is read-only (for example `fly status`, `aws s3 ls`, `terraform plan`). It also refuses `gh repo delete`, `gh secret|variable|ruleset`, and mutating `gh api` calls on repo settings endpoints.

Bash hooks split a command on `&&`, `||`, `;`, pipes and newlines, and look inside `$(…)`, `sh -c`, `eval` and `find -exec`. They skip `VAR=value`, wrappers such as `sudo`, `env` and `npx`, and shell keywords. `test_claude_hooks.py` (`BashBypasses`) covers these routes.

**Permission layer.** `permissions.deny` blocks the mutating forms (`Bash(git push --force*)`, `Bash(git * --no-verify *)`, `Bash(fly deploy*)`, `Bash(terraform apply*)` and others) and edits to governing paths. It holds even where a hook cannot see the command.

**Switching hooks off.** The project's `"disableAllHooks": false` overrides a user setting. Only `claude --settings '{"disableAllHooks": true}'` turns them off, for one run; the git hooks still apply.

**Where the hooks load.** Claude Code reads the project's `.claude/settings.json` from the session's primary working directory ([settings](https://code.claude.com/docs/en/settings)). A session opened in a parent folder or another project runs none of these hooks; the git hooks still run.

**What counts as a deploy command** for `deploy-needs-ask`: `deploy.command`; a package script named `deploy…`, `release…` or `publish…`; `fly deploy`; `wrangler deploy|publish`; `vercel --prod|deploy`; `netlify deploy`; `firebase deploy`; `gcloud … deploy`; `eas submit|update`; a fastlane `release`, `deploy` or `beta` lane; `xcrun altool --upload-app`. A direct request must match a configured verb in a short instruction. The device-test exception compares all shell words of the command. See [Deployment settings](../docs/options.md#the-nightly-deploy) for limits.

**What counts as a whole run** for `full-run-once`: `vitest` or `jest` with no file, `related` or `--findRelatedTests`; `tsc` with `--noEmit` or `-b` and no file; `pytest` or `python -m pytest|unittest` with no path, `-k` or node id; `swift test` without `--filter`; `xcodebuild test` without `-only-testing`; `gradlew test` without `--tests`; an npm, pnpm, yarn or bun script whose text is one of these; `pre-push --full`.

---

## 10. The installer: `adopt.py`

### 10.1 Usage

```
adopt.py <project> [--platform ios|macos|android|react-native|web|python]
                   [--dry-run] [--by <name>] [--secret-scan]
                   [--jscpd-bin <path>] [--measure-tools [build,format,lint,tests]]
                   [--release <version>|latest] [--lower-baselines]
                   [--init | --yes] [--owner <name>] [--product <name>] [--org <name>]
                   [--checks-dir <path>] [--ci]
```

Every flag is described in [docs/options.md](../docs/options.md), and `adopt.py --help` prints them.

| Environment variable | Use |
|---|---|
| `COAST_STANDARDS_CACHE` | Release cache (default `~/.cache/coast-standards/`). |
| `COAST_STANDARDS_RELEASES` | Mirror address for release tarballs. |
| `COAST_STANDARDS_MAIN_ARCHIVE` | Address of `main`'s tarball, used when a version has no tag yet. |
| `COAST_STANDARDS_VERSION_URL` | Address of `main`'s `CHECKS-VERSION`, read as the newest version. |

`--release` and the self-update are the only network use. Tests point all three addresses at local files, so no test reaches the network. A downloaded release whose `CHECKS-VERSION` does not match is refused. The report prints `wrote`, `replaced`, `unchanged`, `kept (builder-edited)` or `would write` for each file.

### 10.2 Platform detection

Without `--platform`, the installer reads `.coast-eng-standards/platform`, or else:

| Found | Platform |
|---|---|
| `Package.swift` with only `.iOS(` / only `.macOS(` | ios / macos |
| `.xcodeproj` whose `SDKROOT` / `SUPPORTED_PLATFORMS` name only `iphoneos` / only `macosx` | ios / macos (both or neither: asks) |
| Gradle files | android |
| `package.json` depending on `react-native` | react-native |
| other `package.json` | web |
| `pyproject.toml`, `requirements.txt`, `setup.py` | python |

### 10.3 What lands where

| Path | Owner | Contents |
|---|---|---|
| `.coast-eng-standards/checks/` | governing | The scanner, its modules and tables, `layout`, `config` (not the verifier). |
| `.coast-eng-standards/hooks/claude-hook.py` | governing | The session hook. |
| `.coast-eng-standards/config.json` | governing; edited by a person | Switches and names (§10.5). |
| `.coast-eng-standards/layout.sh` | governing | The layout table for the `sh` hooks. |
| `.githooks/` | governing | The three git hooks. |
| `.claude/settings.json` | governing keys only | `hooks` and `disableAllHooks` are replaced; `permissions.deny` is merged; other keys are kept. |
| `.coast-eng-standards/platform`, `.coast-eng-standards/standards-version` | governing | The platform, and the adopted release. |
| `.coast-eng-standards/seeds.json`, `.coast-eng-standards/installed.json` | governing | Seed hashes, and the files the last run installed (so later runs remove stale ones). |
| `.coast-eng-standards/paths.json` | governing; written once, then only to follow a moved theme file | Path-class overrides. |
| `.coast-eng-standards/ratchet-baseline.json` | governing | Baselines. |
| `.coast-eng-standards/previous-hooks-path` | governing | The previous hooks path. |
| `.coast-eng-standards/rules-exceptions.json`, `.coast-eng-standards/module-kinds.json` | governing; written by a person | Exceptions, and module kinds. |
| `.coast-eng-standards/xcode-scheme` | optional; written by a person | The Xcode scheme to build. |
| Linter configs | seed | Written when missing; updated while unedited; kept once edited. |
| `.claude/skills/<guide>/SKILL.md` | seed | The writing guides in `skills/` that are not in `writing_guides.off`. A guide switched off is removed while unedited and kept once edited. |
| `docs/domain-rules.md` | seed | Replaced when the shipped copy has a newer release stamp. An edited copy is kept as `docs/domain-rules.v<release>.md`. An unstamped copy is replaced only while it is still the one the installer wrote. |
| `CLAUDE.md` | the marked block only | Rewritten from `TEMPLATE-PROJECT-CLAUDE.md` between `<!-- coast-standards: begin -->` and `end -->`. Broken markers stop the run before anything is written. |
| `.github/workflows/coast-eng-standards-main-check.yml`, `ci_scripts/ci_post_clone.sh` | seed; only with `--ci` | The CI template for the platform (§8.9). A changed copy is kept. |

### 10.4 Idempotency and the preview

A second run changes nothing. The tests check this, along with: `--dry-run` writes nothing, text outside the `CLAUDE.md` block survives, and edited seeds are kept.

After its list of files, `--dry-run` prints `where_it_stands`: `adoption_review.py --platform <p>` run as a child in the project's folder. It is not shipped into projects.

- **Sources.** Each row is a check the release ships, run from the release's `checks/` folder: `check_rules.py --tree` and `--files`, `import_matrix.recognised` and `failures_for`, `project_docs.py --check` and `--deferred`, the path classes for test files, `xcode_graph.describe`. A new row reuses a check; it never re-implements a rule.
- **An older installation.** For a project still in `.coast`, the preview sets `<env_prefix>STATE_DIR` to that folder, so its config, path classes, module kinds and baselines are the ones read.
- **Nothing is written.** No row may write inside the project or inside `.git`. `test_adoption_review.py` compares every file, including the `.git` state folder, before and after.
- **No silent pass.** The scanner counts only when its closing report line is present; a run that ended without one is `NOT MEASURED`. Module rules with no feature module are `NOT JUDGED`. A child that fails prints one `NOT MEASURED` line with its last line of output.
- **No verdict.** The block ends with `This is a measurement, not a verdict.` No line of the preview or the install says a project complies; the tests refuse the words.

### 10.5 Configuration: `.coast-eng-standards/config.json`

Every key, default and layout path is listed in [docs/options.md](../docs/options.md). What a maintainer needs:

- One loader, `config.py`, reads the file for every part of the layer. `config.py --sh` prints it as shell variables for the hooks.
- Defaults are in `config.default.json`. The project file merges over them (objects by key; lists replace), then the run's flags.
- The loader refuses a raised severity, a `layout.state_dir`, a non-list `off`, a non-integer `ratchet_days`, an `auto_update` that is not `true` or `false`, a `full_checks.where` other than `push` or `after-merge`, an unknown `own_checks.off` piece, a `deploy.time` that is not a 24-hour time, and a wrong type in `own_checks`, `deploy`, `fixer`, `notify` or `runs`.
- An `off` switch also counts in the number. `verify_rules.py --config` shows it, for example `enforced by a check 21 of 74 (3 switched off)`.
- `writing_guides.off` names guides from `WRITING_GUIDES` in `adopt.py`. The `CLAUDE.md` block lists only the guides that are on, through the `{{WRITING_GUIDES}}` placeholder.
- `--init` asks one screen of on/off questions per group, then one yes/no question for `auto_update`. An answer that is missing (input ended) keeps that group's defaults. `--yes` writes `config.default.json` byte for byte.
- `layout.json` is the only place that names the layer's paths. Values may refer to other keys as `{key}`. `test_config.py` fails if any shipped file hard-codes an old path.

---

## 11. The linter configs

The configs in `lint/` switch on the rules the documents cite. The verifier fails if a cited rule is missing.

| File | Installed as | Notable settings |
|---|---|---|
| `swiftlint.yml` | `.swiftlint.yml` | `force_unwrapping`, `force_cast`, `force_try` at error; type 300 and file 400 lines as warnings |
| `swift-format.json` | `.swift-format` | Apple swift-format config |
| `eslint.config.mjs` | same | type-checked rules, `no-floating-promises`, react-hooks rules when the plugin is installed |
| `.prettierrc.json` | same | |
| `tsconfig.seed.json` | `tsconfig.json` | a strict starter, written only if the project has none |
| `detekt.yml` | same | `UnsafeCallOnNullableType`, `LargeClass` 300 |
| `lint.xml` | same | `HardcodedText` at error |
| `.editorconfig` | same | ktlint settings |
| `ruff.toml` | same | `B` (bugbear) |
| `mypy.ini` | same | `strict = True` |

---

## 12. Versioning

Every merge to `main` is a new version, and every version is published as a GitHub release.

| What | Where |
|---|---|
| Version | `CHECKS-VERSION` (semantic version, no `v`) |
| Tag and release | `v<version>`, added by CI to every version on `main` without waiting for CI's test run, with a GitHub release whose notes are the version's changelog section (`tools/release_notes.py`) |
| Notes | `CHANGELOG.md`, one `## <version> — <date>` section per version |
| A project's version | `.coast-eng-standards/standards-version`: `1.0.0` from a tarball or tagged clone, `1.0.0+<commit>` otherwise |
| Rules release | First line of each platform rules file: `<!-- coast-standards-release: X.Y.Z -->`, the version in which its text last changed. Old `coast-rules-version: N` stamps count as older than any version. |

A project can install any version with `adopt.py <project> --release <version>`. `--release latest` installs the newest version: the one in `CHECKS-VERSION` on `main`. A version with no tag yet downloads from `main` when `main` holds that version. A rules document from an older version is upgraded at adoption. A copy from the current version that differs is the builder's edit, and is left alone.

### 12.1 Every merge raises the version

While you work, add changelog entries under `## Unreleased`. Before you merge to `main`:

1. Decide which part of the version the change raises.

   | Change | Raise |
   |---|---|
   | Fixes, wording, docs, internal changes | patch |
   | A new check, rule, switch, option or refusal | minor |
   | A change that makes an adopted project's setup stop working | major |

2. Raise it. The tool updates `CHECKS-VERSION`, moves the `## Unreleased` entries into a new `## <version> — <YYYY-MM-DD>` section with your summary sentence, and stamps the platform rule files that changed:

   ```bash
   python3 tools/version.py bump patch "One sentence summarising the change."
   ```

3. Commit the changed files and push to `main`.

What holds this:

- The pre-push hook (`.githooks/pre-push`) refuses a push to `main` whose version is not higher than the one on `main`, or whose changelog has no section for it.
- The pre-commit hook's tests refuse a rules file still marked `unreleased` once the version has moved.
- When `main` moves, CI tags the commit `v<version>` and publishes the release. This does not wait for CI's test run: the pre-push hook already ran the full suite. It fails if that tag already marks another commit.
- An edit made on the GitHub website skips the pre-push hook. If it did not raise the version, CI fails; raise the version in a follow-up commit.

Do not re-adopt projects by hand as part of a merge. Claude Code checks for updates at session start when `auto_update` is on. It defers installation on a dirty or detached checkout. A major version is the exception: the self-update never installs one, and each project adopts it on purpose with `adopt.py <project> --release <version>`.

### 12.2 Publishing a missing release

CI publishes every version. If a version is missing from the releases page, publish it by hand:

1. Open **Actions**, choose **release**, and click **Run workflow**.
2. Enter the version, for example `1.9.1`. Its tag must already exist.

From a terminal:

```bash
gh workflow run release.yml -R Up-Coast/coast-engineering-standards -f version=<version>
```

Publish missing versions oldest first, so the newest one is marked **Latest**.

#### How to write release notes

Add entries to `## Unreleased` in this format as each change lands. Then a release only moves them.

**Format:**

1. After the heading, one sentence that sums up the release.
2. Entries grouped under `### Added`, `### Changed`, `### Fixed` and `### Removed`. Include only the groups that have entries.
3. A final `### Upgrading` section: what an adopting project must do, or "Re-run `adopt.py <project>`. No other changes are needed."

**Each bullet:**

- Is **one line**. Do not wrap it. GitHub release pages show every line break, so a wrapped bullet shows as broken lines.
- Starts with a bold phrase that says what changed, in plain words.
- Follows with one or two sentences: the problem it solves, and what the reader needs to do or set, if anything.
- Names things the way a developer using the tool sees them. Write "the test step of the pre-push hook", not "the tests seat". Write "time limit", not "wall-clock deadline".
- Leaves out history: no incident stories, no dates other than the heading, no "born of", no rule numbers, no task ids, no internal decision numbers.

**Example of a good bullet:**

```markdown
- **A new baseline's deadline is now 90 days out.** A baseline used to have no end date, so a count could stay for ever. Set `ratchet_days` in `.coast-eng-standards/config.json` to change the number of days.
```

---

## 13. Troubleshooting

Refusals a developer meets day to day (a count went up or down, a hanging test, a build warning, another push running, no simulator, jscpd missing, a refused file, a wrong check) are covered in [docs/when-a-check-stops-you.md](../docs/when-a-check-stops-you.md). The cases below are the ones a maintainer meets.

**A ratchet count fell and the push was refused.**

- *What it means:* a scanner count is below its baseline.
- *What to do:* run `adopt.py <project> --lower-baselines` and commit the baseline with the change. An agent may do this, because it only lowers counts.

**"the rules scanner is not installed."**

- *What it means:* the project is not adopted, or its checks are missing.
- *What to do:* run `adopt.py` on the project.

**The session hooks never fire.**

- *What it means:* the session did not start at the repository root, or the settings are missing.
- *What to do:* start at the root, and check `.claude/settings.json` has `hooks` and `"disableAllHooks": false`, and that `.coast-eng-standards/hooks/claude-hook.py` exists.

**The secret scan flagged a test fixture.**

- *What it means:* the value looks like a real credential (`sk-ant-…`, `ghp_…`, `AKIA…`, a PEM header). Values starting `test-`, `fake_`, `dummy.`, `sample-` or `stub-` are already excused.
- *What to do:* excuse the path in `.coast-eng-standards/rules-exceptions.json` (§5.7).

**A signature is wrong.**

- *What it means:* the pattern flags good code.
- *What to do:* fix it in the standards repo with fixtures that prove both directions (§14.1), then re-adopt. Until then, the builder can excuse it (§5.7, §8.6).

**`CLAUDE.md` markers stop the run.**

- *What it means:* the `coast-standards` begin/end markers are out of order, unmatched or duplicated.
- *What to do:* fix the markers so there is exactly one block, then re-run.

---

## 14. Extending

### 14.1 Add a signature

1. Add a row to `checks/rules_signatures.json`, with a `platforms` entry for each platform.
2. Add its id to `EXPECTED_IDS` in `test_check_rules.py`.
3. Add `<id>.fail.<ext>` and `<id>.pass.<ext>` under `checks/tests/plants/<platform>/`.
4. Tag the rule: `[…; check: scan:<id>]` (or `ratchet:` / `advisory:`).
5. Run the tests and the verifier. The verifier's gap count must not rise.
6. Re-adopt the projects that need it.

### 14.2 Add a built-in

1. Write a module beside the scanner.
2. Register its id in `check_rules.builtin_hits`.
3. Set `"kind": "builtin"` on the signature, and add fixtures.

The installer ships every `.py` and `.json` in `checks/` except the verifier's files.

### 14.3 Add a seat

1. In `hooks/pre-push`, add the case behind `wants <name>`, print `gate: <name>`, and report failures as `FAIL` lines.
2. List it under `tools` in `battery.json` for each platform.
3. Tag the rule `tool:<name>`.
4. Add a passing and a failing test in `test_hooks_and_adopt.py`.

Seat exceptions work for the new name automatically.

### 14.4 Add a session hook

1. Add a function and dispatch entry in `claude-hook.py`.
2. Wire it in `claude-settings.json` with a `statusMessage` naming the id.
3. Tag the rule `session:<id>`.
4. Add a test in `test_claude_hooks.py`.

### 14.5 Add a platform

1. Add it to `paths.json`, `rules_signatures.json` and `battery.json`.
2. Write `rules/platform/domain-rules-<p>.md`.
3. Add the `pre-push` case and the linter configs.
4. Add it to `PLATFORMS`, `LINT_DESTINATIONS` and platform detection in the installer.

---

## 15. Tests

```bash
python3 tools/run_tests.py                 # every test, several processes at once
python3 tools/run_tests.py test_scope      # the tests of one file
```

Run from the standards repo root. The whole suite takes two to three minutes. `--jobs N` sets how many test processes run at once; one test file alone runs with `python3 -m unittest`, from `enforcement/checks/tests`. jscpd and node must be installed, or their tests fail.

| File | Covers |
|---|---|
| `test_check_rules.py` | Scanner modes, exceptions, ratchets, and every fixture. |
| `test_verify_rules.py` | The parser, config readers, bins, and the real corpus. |
| `test_corpus_sections.py` | Required sections in every app document. |
| `test_lint_configs.py` | Every cited linter rule is enabled; the ESLint config loads. |
| `test_claude_hooks.py` | Every session hook. |
| `test_hooks_and_adopt.py` | Installer idempotency, seeds, secret scan, git hooks, exceptions, previous hooks, layout moves. |
| `test_adoption_review.py` | The installer preview's measurement on an unsplit app, a modular app, the older and the current layout: nothing written, nothing unmeasured shown as a pass, no verdict. |
| `test_config.py` | The layout table, every switch, `--config`, the questions, and `--yes`. |
| `test_own_checks.py` | The finish-time check: what it takes, the fingerprint, the lock, the time limit, the push seat. |
| `test_full_check.py` | The whole set once per set of commits, `may-run`, and the `full-run-once` refusals. |
| `test_nightly.py` | `check`, `fix`, `deploy`, `schedule`, `red`, and the CI templates. |
| `test_runs.py` | The records branch, the reader and the report. |
| `test_xcode_cloud.py` | The App Store Connect reading, the hours and the pace. |
| `test_xcode_graph.py` | Xcode test selection on written project files, the test count readers, and the hook with a recording `xcodebuild`. |
| `test_xcode_real.py` | The result-bundle, `swift test` and simulator-list readers against the real tools on a throwaway package. Skipped where Xcode is not installed; the macOS CI job runs it. |
| `test_xcode_destination.py` | The simulator choice: automatic, explicit, refused; the per-simulator lock; the hook's gates with a recording `xcrun`. |
| `test_options_reference.py` | Every flag, setting, layout key and switchable name is in `docs/options.md`. |

---

## 16. Limits, stated plainly

The [contract guard](../docs/module-contracts.md#run-the-guard) compares protected evidence between exact commits. A trusted runner can also supply repeated `--allow-change PATH` options before `--verify` or `--evidence-only` to enforce [task boundaries](../docs/module-contracts.md#limit-a-task-to-approved-paths). The installer cannot infer the approved paths or authorize a change. Review the actual effects against the original assignment.

- The scanner reads lines, not program structure. Rules that need a syntax tree are deferred.
- The module check discovers roots by convention or from `.coast-eng-standards/module-kinds.json`. On web and React Native, `import_matrix.py --inventory` shows [file ownership and public entries](../docs/what-gets-checked.md#check-which-files-the-module-check-sees). A shared module has a public boundary. A loose source group has only a direction check. The scanner reads static imports, `require` and `import()` with literal paths. It misses computed paths.
- Kotlin/Java nested members and accessors are not checked for doc comments.
- Warning, lint and format ratchets exist only for Swift. Other platforms run strict.
- The number is computed at adoption. The session-start hook does not recompute it.
- About half the rules are reviewer rules, with no machine check yet.
- Session hooks need a session started at the repository root, and a command-line `--settings` can turn them off for one run.
- `infra-command` reads verbs, not each tool's grammar. A read-only command with several option values before its verb is refused; reorder it.
