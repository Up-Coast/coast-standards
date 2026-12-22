# Working with AI coding agents

*Last updated: 2026-12-22*

Claude Code and Codex can use the same installation. The rules, scanner, Git hooks and deployment checks work independently of the editor. You can use Codex directly without installing Claude Code or the Coast Mac app.

## Codex setup

From a checkout of Coast Engineering Standards version 4.1 or later, run the installer on the project. Add `--platform web` or another platform if detection needs help.

```bash
python3 enforcement/adopt.py /path/to/project --codex --dry-run
python3 enforcement/adopt.py /path/to/project --codex
```

For an existing 2.x or 3.x installation, first follow the [migration guide](options.md#upgrade-from-version-2-or-3) using a version that supports `--codex`. Review the resulting changes. The installer also maintains the Claude Code files so both tools can work on the same project.

1. The first `--codex` run adds one section to the project’s `AGENTS.md`. Future installations refresh that section. Keep your own notes outside the markers. Your personal instructions remain unchanged.
2. Start a new Codex session in the project. Check that it can name the two local rule files and the command for checking changes. A root `AGENTS.override.md` takes precedence, and a large instruction file may hit Codex’s size limit. See [Codex project instructions](https://developers.openai.com/codex/guides/agents-md/).
3. Each clone needs a configured Git hook path. Check `git config --get core.hooksPath` against the project’s layout (normally `.githooks`). A fresh clone needs local setup even when the hook files are committed.
4. For uncommitted changes run the following from the project root. Use the paths in `AGENTS.md` if your layout differs.

```bash
python3 .coast-eng-standards/checks/check_rules.py HEAD WORKTREE --platform web
python3 .coast-eng-standards/checks/own_checks.py --worktree
```

The first example is for web. The scanner judges the diff and new files. The second command checks changed code across the checkout, including staged and untracked files. It leaves the index alone. Exit 1 means a failure, and exit 2 means the check could not finish. Run the tests that demonstrate the behaviour as well. Neither command verifies an earlier commit in a clean checkout.

| Capability | Codex | Claude Code |
|---|---|---|
| Local rules and task index | Project `AGENTS.md` with explicit paths | `CLAUDE.md` with relative imports |
| Staged changes and pushes | Configured Git hooks | Same Git hooks |
| Feedback while editing | Run the commands above | Save and finish hooks when loaded |
| Session permissions and update checks | Use Codex permissions and run updates explicitly | Claude Code session hooks |
| Deployment | The project’s configured runner | The same runner |

A rule labelled `session:` refers to a Claude Code hook. Codex reads the instruction, but this installer does not install a matching Codex permission or session hook. Keep consequential operations behind the appropriate project permissions.

## Which rules apply

The installer puts the numbered rules from one release in `.coast-eng-standards/rules/`. It writes relative imports in `CLAUDE.md` for two documents.

- `.coast-eng-standards/rules/00-priority-rules.md` sets the priorities for every project.
- `docs/domain-rules.md` contains the platform rules for this project.

If your agent does not follow these imports, open both files directly. Read the task index in `CLAUDE.md` and open each guide that applies. For example, moving an authorization query touches architecture, security and testing. Before merging, check the process and completion guides too. Use the project’s own module map to identify consumers.

A new checkout needs no access to the installer's machine to read these rules. Claude Code session start reports missing files. Restore missing files from version control or run the installer for the same release. A count of enabled checks cannot show which guides an agent read.

## Reviewing a restructure

The reviewer compares the full set of changes with the starting revision. Use [the design and contract review](module-contracts.md#review-the-design-before-copying-it) to check whether an existing mechanism is necessary. The agent should tell you directly what became simpler and what still needs attention. Technical evidence belongs in the handoff for the next engineer.

## When the agent should ask you

State the outcome you want and any exceptions to standard behaviour. The agent checks the requirements and agreed contracts first, then uses engineering judgment for details left open. The same [decision criteria](../rules/01-working-style.md#questions-and-decisions) apply to Claude Code and Codex.

If you ask for a review, expect findings. If you ask for changes, your instructions about what to do, how to do it and what to leave alone remain binding. For example, an agent asked to repair retries must keep an explicit requirement to preserve saved choices, even if resetting the form would be simpler.

An independent reviewer compares the changes and their effects with your original instructions and corrections. They should reject any unrequested changes, including inside a permitted file. A local runner can also [limit a task to approved paths](module-contracts.md#limit-a-task-to-approved-paths).

| Situation | What the agent should do |
|---|---|
| A contact was saved before an optional newsletter was archived. | Keep completed work, identify the unavailable choice and let the person skip it explicitly and finish the rest. The engineer can implement this without asking you. |
| A connection failed while checking the newsletter. | Keep the choice pending and allow a safe retry. A timeout cannot establish that the newsletter was archived. |
| A feature explicitly requires every selection to succeed. | Follow that requirement. Preserve progress and show what still needs attention. |
| A replacement newsletter exists, but the scope of the original consent is unclear. | Leave the person unsubscribed from the replacement. Check the consent terms. If a policy decision is still needed, raise it once in chat. Never infer consent. |

Expect a direct question only for a consequential unresolved choice or a required authorization. The agent should explain the user impact, recommend an option and keep working on independent tasks. It should handle related edge cases under the same decision.

## Workspace housekeeping

Both agents read the [workspace rules](../rules/10-development-environment.md) when creating temporary files. For repeated builds, ask for the space used before and after, the evidence kept and the reason for any large files left behind. The same guidance applies when another agent resumes a task.

The installed hooks remove their own temporary file lists and successful finish-time output. They keep the result summary and the latest failure or incomplete log for each check key. The hooks do not sweep your workspace. A reviewer checks the agent’s other temporary outputs and the evidence needed for handoff.

A stop message can flag work missing from the default branch. It grants no permission to merge, push, deploy or delete a branch. For a local or review-only assignment, keep the work at the requested destination and report its status.

## What Claude Code sees

| When | What |
|---|---|
| Session start | A summary: platform, number of enforced rules, baseline counts and deadlines, and what will refuse it. When the run records say the default branch is red, a line saying so. |
| After each file it saves | The scanner's findings for that file |
| Before each commit | The scanner on the staged changes. Any failure blocks the commit. |
| When it ends its turn | Format, lint, types and the direct tests of the files it changed in this session. Any failure keeps the turn going, with the failure lines. |
| Always, in `CLAUDE.md` | A block the installer keeps current: where the rules are, the enforced count, and the files it must not edit |

## What Claude Code blocks

When the corresponding hooks are installed and enabled, they check the following actions. They supplement the permissions of your tools and accounts.

| Action | Why |
|---|---|
| Editing the files that define the checks | An agent must not change its own guard-rails |
| Running `cd somewhere && …` chains | A chained `cd` hides where a command ran; use absolute paths |
| Changing cloud infrastructure (Fly, Cloudflare, Terraform, AWS, GitHub secrets and rulesets) | It must ask you first. Read-only commands still work. |
| Skipping hooks (`--no-verify`) or force-pushing | That turns the checks off or rewrites history |
| Ending its turn with commits that are not on the default branch | The first reminder flags outstanding integration. Follow the assigned handoff even when the hook mentions the default branch |
| Ending its turn while format, lint, types or the direct tests fail on the files it changed | Its own work is checked while it is still in front of it |
| A second whole test run or whole type check on commits that already had one | The whole suite runs once per set of commits; after that, only what failed and what changed |
| Running a recognized deploy command without a direct request | The hook checks a per-session decision or an exact listed device-test command. It leaves message text out of the decision file. See [Deployment settings](options.md#the-nightly-deploy) |

A person can switch individual session hooks off in `.coast-eng-standards/config.json`. See [Options](options.md).

## When the agent is refused

It should say what was refused and stop. If it thinks the check is wrong, it should name the check and the reason. A person can then set the check aside with a dated entry. See [When a check stops you](when-a-check-stops-you.md).

## Claude Code setup

1. Run the installer. It writes the hooks into `.claude/settings.json` and keeps your other settings in that file.
2. Start Claude Code in the project's own folder. Claude Code reads `.claude/settings.json` only from the session's primary working directory, so a session opened in a parent folder runs none of these hooks. The session's start shows `Coast Engineering Standards — what this session is held to:` when they loaded. The git hooks run either way. See [Where the checks run](where-the-checks-run.md#my-agent-was-not-stopped-by-the-finish-time-check-or-the-session-hooks-did-not-run).

`disableAllHooks: true` in your personal Claude Code settings does not turn these hooks off. The project file sets it to `false`, which takes priority.

## The Claude Code install skill

Each release includes one skill folder, `skills/adopt-coast-standards/`. It tells an agent how to fetch a release, dry-run the installer, ask you the few real questions, and then install or upgrade.

1. Copy the folder into `~/.claude/skills/` (all projects) or your project's `.claude/skills/`.
2. Ask the agent to adopt or upgrade Coast Engineering Standards.

The skill contains nothing else. The rules, checks and hooks live in your project, where the agent reads them.
