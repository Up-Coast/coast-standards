---
name: adopt-coast-standards
description: Install or upgrade Coast Engineering Standards (engineering rules for AI-built software, plus the checks that enforce them) in the current project. Use when asked to adopt, install, set up or upgrade Coast Engineering Standards, or to add coding-standard checks and git hooks to a repository. Fetches a published release; the installer copies the rules and checks into the project.
---

# Adopt Coast Engineering Standards

This skill says where the releases are and how to run the installer. The installer copies the rules, checks and hooks into the project. From then on they belong to the project, like any other dependency.

- Releases: https://github.com/Up-Coast/coast-engineering-standards/releases
- Installer: `enforcement/adopt.py` inside any release.

## Steps

1. **Confirm the target and version.** Check the assigned branch, local edits, installed version and any pinned handoff before installing. For an existing project use a trusted installer with the requested `--release` for preview and installation. For a first install follow [Get the newest release](https://github.com/Up-Coast/coast-engineering-standards/blob/main/docs/quickstart.md#2-get-the-newest-release). It sets `$v`. Preserve existing cache directories.

2. **Do a dry run and show the user the list of files and the measurement.** Nothing is written, installed or built.

   ```bash
   python3 ~/.cache/coast-standards/$v/enforcement/adopt.py <project> --dry-run
   ```

   The block that starts `Where this project stands` measures the existing code: what the rules refuse in it, the modules the checks recognise, documentation gaps and test files. Relay it as printed.

   - `NOT MEASURED` and `NOT JUDGED` are not passes. Say them as they are.
   - The `modules` row is what the checks recognise today. Never turn it, or a count of folders, into a number of modules the project must have.
   - Tell the user the install and the compliance work are separate, and that the measurement sizes the second.

3. **Ask the user only what the dry run did not answer.** Phrase each question as a recommended default they can turn down.

   | Question | When to ask | Where the answer goes |
   |---|---|---|
   | Which platform? | The installer could not tell | `--platform ios\|macos\|android\|react-native\|web\|python` |
   | Where is the theme file (colours, fonts, spacing)? | The dry run did not find one | The `theme` entry in `.coast-eng-standards/paths.json` (the user's file to edit) |
   | Whose name goes on the baselines? | The git user name is wrong | `--by <name>` |
   | The builder's name and the product's name | Always | `--owner <name>`, `--product <name>` (used in every refusal message and the `CLAUDE.md` block) |
   | Should any rule, pre-push check or session hook be off? | Always | See below |
   | Is there a check this machine cannot run yet (for example, a build that needs secrets)? | Always | A dated skip in `.coast-eng-standards/rules-exceptions.json`, never a permanent switch-off |

   The installer asks the on/off questions itself when run in a terminal. From an agent session, either:
   - pass `--yes` (everything on), then have the user put their answers in `.coast-eng-standards/config.json`, or
   - have the user run `adopt.py <project> --init` in a terminal themselves.

4. **Install.** Use the same release and options you previewed. Add `--codex` to both commands for Codex instructions. Review the actual diff, stage only installation changes and respect the assigned branch and permissions for commits and pushes. Check the configured schedule before reporting verification.

   ```bash
   python3 ~/.cache/coast-standards/$v/enforcement/adopt.py <project>
   ```

5. **Tell the user what changed:**
   - the files added,
   - the "rules enforced by a check" number the installer printed,
   - the baselines (counts of existing problems that may only go down) and their deadline, 90 days out,
   - the version now recorded in `.coast-eng-standards/standards-version`,
   - what is still not verified: the existing code the baselines count, any count a tool did not finish measuring, and the review of modules, public entry points, cycles, data boundaries, documentation, tests and ownership.

   Never say the project is compliant because the installer finished or a scan passed. [Adopt in an existing project](https://github.com/Up-Coast/coast-engineering-standards/blob/main/docs/existing-projects.md) has the review, the sequence after the install and what each step leaves unverified.

## Check the current source after installation or upgrade

Run `python3 .coast-eng-standards/checks/project_docs.py --deferred` from the project root using the installed checks path. Tell the owner which effects are explicitly deferred and which possible stubs need review. Report inventory errors. Do not treat these as permission to implement features, rewrite tests or mark old code as approved.

## Upgrading

Claude Code checks for updates at session start on projects where `auto_update` is on in `.coast-eng-standards/config.json` (the default). To upgrade by hand, run the installer again with a newer release:

```bash
python3 ~/.cache/coast-standards/<any version>/enforcement/adopt.py <project> --release <new version>
```

The installer replaces governed files and retains local settings and edited writing guides. Review any project-specific changes before committing.

## Rules for the agent

- **Never edit these by hand:** `.coast-eng-standards/` (the checks, the session hook, the config, the baselines), `.githooks/`, `.claude/settings.json`, or the rules document. They define the project's checks. Change the checks by upgrading.
- **The config and the exceptions file belong to the user.** Tell them what to write; do not write it yourself.
- **Never pass `--no-verify`.** When a check stops you, read the refusal line: it names the rule and what to do. For more, read `docs/when-a-check-stops-you.md` in the release.
