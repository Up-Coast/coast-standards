# Adopt in an existing project

*Last updated: 2026-12-23*

Adopting the standards in a project that already has code is two separate pieces of work:

| Work | What it is | How long |
|---|---|---|
| Install the checks | Run the installer. It copies the rules, checks and hooks into the project and counts existing problems into baselines. | About ten minutes, plus one build of your project. |
| Bring the code into compliance | Review the existing code against the rules and change it. | Sized by what the preview measures. A project that already follows the rules needs a review and no changes. An app in one module is a restructuring project. |

A finished install means the checks are installed. It does not mean the project complies. The installer says so in its last lines, and no command in this layer prints that a project is compliant.

## Measure before you change anything

The installer preview lists every file it would write, then measures the project as it is. It writes nothing, installs nothing and starts no build.

```bash
python3 ~/.cache/coast-standards/$v/enforcement/adopt.py /path/to/your/project --dry-run
```

The measurement is the block that starts with `Where this project stands`:

| Row | What it counts | Where it comes from |
|---|---|---|
| `installation` | The installed version and layout, if any. An installation in the older `.coast` folder is read where it is. | The state folder |
| `rules, whole tree` | Refusals from the rules that read the whole tree, by rule, and the counts a baseline would hold. Once the checks are installed, these refusals block a push to the default branch. | `check_rules.py --tree` |
| `rules, existing code` | Lines the rules would refuse if they were written today, by rule. A commit is judged on the lines it adds, so most of these wait until their line is next edited. The row names the exception: a rule that the whole-tree row also counts is judged on every line of a file a commit changes, so that file is refused at its next commit. | `check_rules.py --files` over every code file |
| `modules` | The modules the module check recognises, with their kinds. | `import_matrix.py` |
| `module rules` | Entry, layering and cycle failures between those modules. | `import_matrix.py` |
| `documentation` | Modules with no overview and functions with no description. | `project_docs.py --check` |
| `unfinished work` | Declared deferrals and possible stubs. | `project_docs.py --deferred` |
| `tests` | Test files the path classes find. | `paths.json` |
| `xcode tests` | The test targets an Xcode project declares, and code no test target depends on. | `xcode_graph.py describe` |
| `ownership` | Whether an owners file exists. | `CODEOWNERS` |
| `not measured here` | What the preview cannot measure. | |
| `for a reviewer` | What no check can judge. | |

A row that could not be measured says `NOT MEASURED` and why. A rule that cannot be judged says `NOT JUDGED`. Neither is a pass.

The same checks run one at a time from the release, in your project's folder. Each of these reads only:

```bash
checks=~/.cache/coast-standards/$v/enforcement/checks
python3 $checks/check_rules.py --tree --platform <platform>
python3 $checks/import_matrix.py --platform <platform>
python3 $checks/import_matrix.py --platform web --inventory      # web and React Native: each module's files and entries
python3 $checks/project_docs.py --platform <platform>            # the module and declaration reference, printed
python3 $checks/project_docs.py --platform <platform> --check
python3 $checks/project_docs.py --platform <platform> --deferred
python3 $checks/xcode_graph.py describe --scheme <scheme>        # Xcode projects
python3 $checks/xcode_destination.py list --scheme <scheme>      # Xcode projects: the simulators the tests can use
```

### What the preview does not measure

- **The build, lint, format and duplicated code.** They need your project's tools. The install runs them once and records the counts as baselines.
- **Whether the tests pass, and what they cover.** The preview counts test files.
- **Cycles between Swift or Gradle modules.** The build refuses those, so the module check does not search for them.
- **The module rules, when no feature module is recognised.** There is nothing to check imports between.
- **Everything in `for a reviewer`.**

## The module count is not a target

The `modules` row lists what the module check recognises today. It is not a number to reach.

- No rule sets a module count. The rule is that each module is named for what it does and has a designed public interface.
- A count of folders is never a count of modules. A folder is a module only when the module check recognises it as one: a Swift package target, a Gradle module, a workspace package or module folder, or a Python package. See [Modules](what-gets-checked.md#modules).
- An app in one module gets an advisory, never a refusal. Splitting it is design work for a person: decide what each part of the product does, then draw the modules from that.

Do not create modules to match a folder listing, and do not report a folder listing as the modules a project must have.

## The review

The compliance work is a review of seven things, in this order. Later items depend on earlier ones.

| Review | Decide | What a check tells you | What only a person can judge |
|---|---|---|---|
| Modules | What each module is for, and where each file belongs. | The recognised modules and their kinds. | Whether the split matches what the product does. |
| Public entry points | What each module offers to the others. | Web and React Native: `import_matrix.py --inventory` prints each module's entry files. Every platform: imports that reach past an entry. The reference from `project_docs.py` lists declarations; a listed declaration is not necessarily public. | Whether each interface is the designed one, or every function that happened to be reachable. |
| Cycles | Which way each dependency points. | Web, React Native and Python: cycles in `module rules`. Swift and Gradle: the build. | Which module gives way: a lower shared module, or an interface the app wires in. |
| Data boundaries | Which module owns each stored record, and what crosses between modules, users and services. | Counts for rules such as personal data in logs. Imports of another module's storage. | Who may read and write each record. Use [Protect module APIs](module-contracts.md) for what callers rely on. |
| Documentation | What each module's overview and each public function says. | Missing overviews and undescribed functions. | Whether the words are true. |
| Tests | Which behaviour each test proves. | Test files found, tests with no acceptance criterion named, and code no test target depends on. | Whether the tests would fail if the behaviour broke. |
| Ownership | Who owns each module. | Whether an owners file exists. | That each module has one owner, and that the owner agrees. |

## The sequence

### Before the install

Nothing in this part changes a file.

1. Finish active sessions and pushes. Start from a clean branch.
2. Run the preview and read `Where this project stands`.
3. Decide what this adoption covers. Record the rest as tickets, with the measured counts.

### The install

1. Run the installer. See the [quickstart](quickstart.md).
2. Review `git status --short`. Stage only the installation files and commit them alone.
3. Read the baselines the installer recorded in `.coast-eng-standards/ratchet-baseline.json`. Each is a count of existing problems that may only fall, with a deadline. A line that says a tool did not finish means that count was not measured.

### After the install

Repeat these steps for each batch of changes.

1. Change one thing from the review.
2. Run the rules preflight before any long build. It checks the staged changes, the pending edits and the whole tree, and leaves the index alone.

   ```sh
   python3 .coast-eng-standards/checks/check_rules.py --preflight --platform <platform>
   ```

3. Run the finish-time check on the changed files. Exit 0 is a pass, 1 a failure and 2 `NOT JUDGED`.

   ```sh
   python3 .coast-eng-standards/checks/own_checks.py --worktree
   ```

4. Commit. The commit hook runs the scanner and the finish-time check on what is staged.
5. Check the commits as a range. A clean checkout cannot replay earlier commits, so name the real base and head.

   ```sh
   python3 .coast-eng-standards/checks/check_rules.py <base> <head> --platform <platform>
   ```

6. When a baseline count fell, record it: `adopt.py <project> --lower-baselines`.
7. Before a deploy, verify the exact commit: `python3 .coast-eng-standards/checks/nightly.py verify`. See [What actually reaches deployment](where-the-checks-run.md#what-actually-reaches-deployment).

## What each step leaves unverified

| After | Verified | Still not verified |
|---|---|---|
| The preview | The counts it printed. | The build, lint, format, test results, duplicated code, and every reviewer judgement. |
| The install | The checks are in place. The baselines hold the counts the tools produced. No secret is in a tracked file. | Existing code. A baseline permits what it counts. A tool that did not finish left its count unmeasured. |
| A clean preflight | The rules on the staged changes, the pending edits and the whole tree. | Format, lint, the build, the tests, and commits already made. |
| A range check | The rules on the lines those commits added. | Lines the commits did not touch. |
| The finish-time check | Format, lint, types and the direct tests of the changed files. | The whole suite. `NOT JUDGED` verified nothing. |
| A push to the default branch | What the configured schedule runs at a push. | With `after-merge`, the build and the wider tests, printed as `PENDING`. |
| `nightly.py verify` printing `VERIFIED <commit>` | Every configured check on that exact commit. | The rules only a reviewer can judge. |

Report an adoption by these rows: what was installed, what was measured, what was changed, and what is still not verified. Never report it as compliant because the installer finished or a scan passed.

## Next

- [Quickstart](quickstart.md): the install itself.
- [What gets checked](what-gets-checked.md): the rules a check holds, and the ones a reviewer holds.
- [Where the checks run](where-the-checks-run.md): which checks run at a commit, a push and before a deploy.
