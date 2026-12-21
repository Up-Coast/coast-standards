# Working with AI coding agents

*Last updated: 2026-12-21*

AI coding agents do not reliably follow written rules. Coast Engineering Standards turns the rules into scripts, so the agent gets a verdict in seconds while the code is still in front of it.

## Which rules apply

The installer puts the numbered rules from one release in `.coast-eng-standards/rules/`. It writes relative imports in `CLAUDE.md` for two documents.

- `.coast-eng-standards/rules/00-priority-rules.md` sets the priorities for every project.
- `docs/domain-rules.md` contains the platform rules for this project.

If your agent does not follow these imports, open both files directly. Read the task index in `CLAUDE.md` and open each guide that applies. For example, moving an authorization query touches architecture, security and testing. Before merging, check the process and completion guides too. Use the project’s own module map to identify consumers.

A new checkout needs no access to the installer's machine to read these rules. Session start reports missing files. Restore missing files from version control or run the installer for the same release. A count of enabled checks cannot show which guides an agent read.

## What the agent sees

| When | What |
|---|---|
| Session start | A summary: platform, number of enforced rules, baseline counts and deadlines, and what will refuse it. When the run records say the default branch is red, a line saying so. |
| After each file it saves | The scanner's findings for that file |
| Before each commit | The scanner on the staged changes. Any failure blocks the commit. |
| When it ends its turn | Format, lint, types and the direct tests of the files it changed in this session. Any failure keeps the turn going, with the failure lines. |
| Always, in `CLAUDE.md` | A block the installer keeps current: where the rules are, the enforced count, and the files it must not edit |

## What the agent is blocked from doing

These are refused in every permission mode:

| Action | Why |
|---|---|
| Editing the files that define the checks | An agent must not change its own guard-rails |
| Running `cd somewhere && …` chains | A chained `cd` hides where a command ran; use absolute paths |
| Changing cloud infrastructure (Fly, Cloudflare, Terraform, AWS, GitHub secrets and rulesets) | It must ask you first. Read-only commands still work. |
| Skipping hooks (`--no-verify`) or force-pushing | That turns the checks off or rewrites history |
| Ending its turn with commits that are not on the default branch | A session's work ends merged into the default branch and pushed there; a pushed work branch is a backup, not done |
| Ending its turn while format, lint, types or the direct tests fail on the files it changed | Its own work is checked while it is still in front of it |
| A second whole test run or whole type check on commits that already had one | The whole suite runs once per set of commits; after that, only what failed and what changed |
| Running a deploy command when your latest message did not ask for a deploy | Work is merged and stops there; deploys happen when you ask, or nightly |

A person can switch individual session hooks off in `.coast-eng-standards/config.json`. See [Options](options.md).

## When the agent is refused

It should say what was refused and stop. If it thinks the check is wrong, it should name the check and the reason. A person can then set the check aside with a dated entry. See [When a check stops you](when-a-check-stops-you.md).

## Setup

1. Run the installer. It writes the hooks into `.claude/settings.json` and keeps your other settings in that file.
2. Start Claude Code in the project's own folder. Claude Code reads `.claude/settings.json` only from the session's primary working directory, so a session opened in a parent folder runs none of these hooks. The session's start shows `Coast Engineering Standards — what this session is held to:` when they loaded. The git hooks run either way. See [Where the checks run](where-the-checks-run.md#my-agent-was-not-stopped-by-the-finish-time-check-or-the-session-hooks-did-not-run).

`disableAllHooks: true` in your personal Claude Code settings does not turn these hooks off. The project file sets it to `false`, which takes priority.

## The install skill

Each release includes one skill folder, `skills/adopt-coast-standards/`. It tells an agent how to fetch a release, dry-run the installer, ask you the few real questions, and then install or upgrade.

1. Copy the folder into `~/.claude/skills/` (all projects) or your project's `.claude/skills/`.
2. Ask the agent to adopt or upgrade Coast Engineering Standards.

The skill contains nothing else. The rules, checks and hooks live in your project, where the agent reads them.
