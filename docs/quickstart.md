# Quickstart

*Last updated: 2026-12-23*

The install takes about ten minutes, plus one build of your project. You need macOS or Linux, `git`, and Python 3.10 or newer.

The install puts the checks in place. It does not bring existing code into compliance. That is separate work, sized by what the preview in step 3 measures: see [Adopt in an existing project](existing-projects.md).

**Already using version 2 or 3?** Read the [version 4 migration steps](options.md#upgrade-from-version-2-or-3) before installing. The project directory, environment prefix and scheduled commands change.

## 1. Install the programs the checks run

The checks use your platform's own linter, formatter and test runner. Install them first, so your first push is not refused for a missing program.

| Your project | Install |
|---|---|
| iOS, macOS | Xcode, then `brew install swiftlint swift-format` |
| Android | `brew install ktlint` (detekt comes through the Gradle plugin) |
| React Native, web | `npm install` in the project (`tsc`, `eslint` and `prettier` run from its `node_modules`) |
| Python | `pip install ruff mypy pytest` (without `pytest`, the tests fall back to `unittest`) |
| Every project | `npm install -g jscpd@5.1.2` (the duplicate-code check) |

`gh` (`brew install gh`) is optional. Without it, the branch-protection check is skipped, not failed. Pinned versions are in [enforcement/TOOLCHAIN.md](../enforcement/TOOLCHAIN.md).

## 2. Get the newest release

If you already have a trusted release, use its installer with `--release latest` for both preview and installation. For a first installation, get a shallow copy of the published tag. Use the same terminal for the remaining steps.

```bash
v=$(curl -fsSL https://api.github.com/repos/Up-Coast/coast-engineering-standards/releases/latest |
  python3 -c 'import json,re,sys; print(re.fullmatch(r"v([0-9]+[.][0-9]+[.][0-9]+)", json.load(sys.stdin)["tag_name"]).group(1))') &&
  git clone --quiet --depth 1 --branch "v$v" https://github.com/Up-Coast/coast-engineering-standards.git "$HOME/.cache/coast-standards/$v"
```

Stop if the download fails. If the directory already exists, inspect it. Reuse a trusted copy with the matching `CHECKS-VERSION` and `enforcement/adopt.py`, or choose a fresh location. Leave any unexpected contents in place.

## 3. Preview the changes

Using Codex? Add `--codex` to both installer commands below. It installs project instructions alongside those for Claude Code. See [Codex setup](ai-agents.md#codex-setup).

This lists every file the installer would add or replace. It then measures the project as it is, under `Where this project stands`: what the rules refuse in the existing code, the modules the checks recognise, documentation gaps and test files. It writes nothing, installs nothing and starts no build.

```bash
python3 ~/.cache/coast-standards/$v/enforcement/adopt.py /path/to/your/project --dry-run
```

A row that says `NOT MEASURED` or `NOT JUDGED` is not a pass. The module count is what the checks recognise today, never a number to reach. [Adopt in an existing project](existing-projects.md) explains each row.

If the installer cannot tell your platform, add `--platform` with `ios`, `macos`, `android`, `react-native`, `web` or `python`.

## 4. Install

```bash
python3 ~/.cache/coast-standards/$v/enforcement/adopt.py /path/to/your/project
```

1. Answer the on/off questions, or press Enter to keep everything on. They appear once, at a terminal. Add `--yes` to skip them.
2. Wait a few minutes. A first install builds your project once to measure where it stands.
3. Check the closing lines. They print the version your project now carries, and say that installed checks are not compliance.

The installer stops if it finds a secret in any tracked file.

What it adds:

| Where | What |
|---|---|
| `.coast-eng-standards/checks/` | The checks |
| `.githooks/` | The git hooks (`pre-commit`, `commit-msg`, `pre-push`) |
| `.coast-eng-standards/hooks/`, `.claude/settings.json` | Claude Code session checks |
| `.coast-eng-standards/config.json` | Your settings (see [Options](options.md)) |
| `.coast-eng-standards/ratchet-baseline.json` | Baselines (see below) |
| `.coast-eng-standards/standards-version` | The installed version |
| `docs/domain-rules.md` | The rules for your platform, if you had no copy |
| Linter config | For your platform, if you had none |
| `CLAUDE.md` | Instructions for Claude Code |
| `AGENTS.md` | Instructions for Codex when you use `--codex` |

## 5. Review the changes

**Run the rules preflight before a long build or test run**, including when upgrading or moving code. Run it from the project root after each substantial batch of edits and once more with your intended changes staged. The installer prints the command for your platform and checks directory. For a default iOS project use

```sh
python3 .coast-eng-standards/checks/check_rules.py --preflight --platform ios
```

The scanner checks the staged changes first, then pending edits and new files, and also runs the whole-tree rules. It reports both versions of a partially staged file when their failures differ. It leaves the index untouched. Review unrelated work separately. A `--tree` pass alone omits added-line checks such as declaration documentation and user-facing strings. A clean checkout cannot replay earlier commits. Use the actual base and head for a committed change.

The preflight covers rules. Formatting, lint, builds, tests and project hooks still need their own results. Do not report completion on the strength of installation or a scanner pass. [What each step leaves unverified](existing-projects.md#what-each-step-leaves-unverified) lists what is proven after the install, the preflight, a range check and a push.

In the project directory, run `git status --short`. Stage only the reviewed installation files with `git add -- <paths>`. Check `git diff --cached` and commit on the agreed branch. Push only when authorized.

The standards check pushes to the default branch. The configured [check schedule](where-the-checks-run.md) determines which checks run then. Existing issues such as duplicate code can still block integration.

## What a baseline is

The installer records counts for checks that allow existing findings, with a default deadline of 90 days. Duplicate code has no allowance.

- A count may go down, never up.
- After the deadline, the count must be zero.

## Updating later

Claude Code checks for an update at session start and defers installation on a dirty or detached checkout while `auto_update` is on (the default). A new major version is never installed automatically. See [Automatic updates](options.md#automatic-updates). To update by hand:

```bash
python3 ~/.cache/coast-standards/$v/enforcement/adopt.py /path/to/your/project --release latest
```

Use a version number instead of `latest` to take a specific release, for example `--release 1.2.0`. The installer replaces its own files, keeps files you edited, and lowers any baseline count that fell. Review the changes as in step 5.

## For AI coding agents

To have an agent do the install, copy `skills/adopt-coast-standards/` from any release into `~/.claude/skills/` (all projects) or your project's `.claude/skills/`. The skill tells the agent where the releases are and to dry-run and ask you first. See [Working with AI coding agents](ai-agents.md).

## Next

- [Adopt in an existing project](existing-projects.md): the review of existing code that follows the install.
- [Options](options.md): every setting, installer flag and file.
- [How it works](how-it-works.md): what runs, and when.
- [When a check stops you](when-a-check-stops-you.md): what to do after a refusal.
