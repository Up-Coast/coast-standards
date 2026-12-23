# Coast Engineering Standards

*Last updated: 2026-12-23*

Engineering rules for software built with AI coding agents, and the checks that enforce them.

Install it into a project and every commit and push is checked against the rules. An AI agent working in the project also knows the rules: what must stay DRY, where user-facing text lives, which imports are forbidden, and what a review must return.

Supported platforms: iOS, macOS, Android, React Native, web (TypeScript) and Python services. Full documentation with search: [up-coast.github.io/coast-engineering-standards](https://up-coast.github.io/coast-engineering-standards/).

Use [Codex or Claude Code](docs/ai-agents.md). Add `--codex` to the installer command for project-level `AGENTS.md` instructions. Both use the same local rules and Git hooks. The session hooks below run in Claude Code only.

Both agents [handle routine engineering decisions](docs/ai-agents.md#when-the-agent-should-ask-you) and follow [workspace housekeeping](docs/ai-agents.md#workspace-housekeeping) during builds and handoffs.

## How this repo came to be

*Original author’s account from the Claude-only period. For current agent support see [Working with AI coding agents](docs/ai-agents.md).*

[Scroll past this section for installation info...]

Hi there, I'm Abbey. I am an iOS engineer (Intel/Mastercard) turned psuedo-short-lived system architect (Rivian) turned product manager (Rivian). I'm now teaching product strategy to both technical and non-technical folks, for FREE through my social venture, the [Tech Access Initiative](https://upcoast.ca/tech-access-initiative).

This project started in July 2026 when I first started using AI to code. I was a late bloomer because for the previous 18 months I had been building that free product strategy course and it's 200 page companion workbook and doing those things right took time! 

Because I was late, I didn't START until Fable. On the coding side I had played around a little bit with Replit, and had used Co-pilot in the very early days when it was essentially auto complete. But mostly, I had plenty of experience using it as a non-technical user for research, projections, and drafting reports. I knew from that experiende that what AI considers best practice and common sense is quite a bit different than I do. With research and writing I don't care because I use it for first drafts and edit extensively anyway. 

But for coding it's different. I don't want to edit the code, I don't want to see the code. 

The code is not my thinking. The features, the way they work, the architecture of the product, and the way the product and the product's code works...that is where I want my thinking time spent. I don't want to have to think about all the engineering rules I need to put into place each time I request work be done by AI but if I don't, the AI always does the dumbest fucking shit. 

So, this project is the result of solving my own problem: I get really frustrated when AI doesn't follow basic simple best practices in coding. (Y'know...like having one source of truth or not hard-coding things) And I have absolutely zero interest in prompt engineering. I want the AI to be my engineering team. I don't mind acting as the architect, I have the skills to do so, but I don't want to be it's tech lead and have to remember each time to treat it like a baby junior engineer who has to be reminded of the basics each and everytime.

So, I thought to myself, 

>"how can I use AI for coding, as my engineer, while I maintain full product control (aka not vibecoding), and never have to look at the code?"

Before I even started coding, because I didn't want to be influenced by my experience with the AI, I documented everything that I felt makes a code base a good code base. I spent hours upon hours having a meeting with my Granola transcriber and later chatting with Claude, listing out everything I thought was important and how I would design a system of controls. It was kind of a dream come true. I'm a super nerd about information organization, it was a lot of fun to document an entire system like this.

I then had Claude add all OWASP recommendations and after that I had it search the developer communities for the platforms these standards cover in order to surface up platform specific community recommended coding rules and guidelines.

Everything in this repo is written by Claude (except this single section of the README), so you will sometimes see language that is flowery or without purpose but it's AI talking to AI. This repo isn't for you, it's for your AI, so I decided to do an experiment and see if I could be completely hands off the actual code with this also. 

NOTE: I have not read or edited any of the documentation. I have had many different sessions do reviews but that isn't foolproof. Expect a small margin of error in the documentation. If you find anything please submit an issue!

I don't know if using these saves time, or tokens. I do however think they save a lot of headaches. One thing that is neat to see is that even though the AI should be following these rules, sometimes it doesn't. And we expect that. In addition to rules, the system also has checks built in. Often at the end of work I will see the push blocked by one of the checks because a rule was not followed. 

Then the AI will fix it and try again. So this might take more tokens and more time initially. But it comes back with bugs less. In either case, these checks are automatic, I don't manage them, so they don't necessarily take more of my time. I think working with these standards means less human time overall because there are less regressions, less bugs, less skipped work. Plus honestly, I enjoy the experience of working with AI and am just happier using them than the experience I have had building without them.

I assume this can be used with other AI coding systems however I have only used Claude so it hasn't been tested anywhere else and some files such as CLAUDE.md would need to be renamed and likely restructured. 

Abbey

## Install it into a project

In these documents, the **builder** is the person building the product with AI agents: an engineer, a product manager, or anyone else directing the work.

You need macOS or Linux, `git`, and Python 3.10 or newer. The [quickstart](docs/quickstart.md) is the short version of these steps.

1. Install the programs the checks run: your platform's linter, formatter and test runner, plus `jscpd`. The list per platform is in the [quickstart](docs/quickstart.md).

   ```bash
   npm install -g jscpd@5.1.2
   ```

2. Fetch the newest release into `~/.cache/coast-standards/<version>/`. The [quickstart](docs/quickstart.md) shows how to fetch the published tag and set `$v` to the version.

3. Preview what the installer would change. Nothing is written. The preview also measures the existing code against the rules. Bringing that code into compliance is separate work from the install: see [Adopt in an existing project](docs/existing-projects.md).

   ```bash
   python3 ~/.cache/coast-standards/$v/enforcement/adopt.py /path/to/your/project --dry-run
   ```

4. Run the installer. At a terminal it asks the on/off questions once (see [Customize](#customize)). Press Enter to keep everything on.

   ```bash
   python3 ~/.cache/coast-standards/$v/enforcement/adopt.py /path/to/your/project
   ```

5. Review `git status --short`, stage only the installation changes and inspect `git diff --cached`. Commit on the agreed branch. Push only when authorized.

6. Name your project's type in its `CLAUDE.md`: app, backend service, data/ML pipeline, or library/CLI. [`rules/PROJECT-TYPES.md`](rules/PROJECT-TYPES.md) says which rules apply to each. A project with a frontend and an API is two types, one per part.

7. Optional: edit `docs/domain-rules.md` to fit your product. Delete sections that do not apply and add your own rules. Keep every rule checkable: a reviewer must be able to answer "does this change break the rule?" with yes or no.

8. Optional: paste [`TEMPLATE-CLAUDE.md`](TEMPLATE-CLAUDE.md) around the block the installer wrote into `CLAUDE.md`, and fill in the blanks.

9. Optional: install the [BuilderOS](https://github.com/BuildGreatProducts/builder-os) skills (MIT, by Build Great Products). Some rules name three of them: `build-loop-claude-code`, `design-better` and `design-system`. No check depends on them.

   ```bash
   npx skills add BuildGreatProducts/builder-os
   ```

To have an AI agent do the install, give it the skill in [`skills/adopt-coast-standards/`](skills/adopt-coast-standards/SKILL.md). Copy that folder into `~/.claude/skills/` or the project's `.claude/skills/`.

Every task starts with two documents. The [priority rules](rules/00-priority-rules.md) set the order of decisions. The project's `docs/domain-rules.md` gives the rules for its platform. The installer puts both in the project and lists the other numbered guides by task in `CLAUDE.md`. Read all the guides that apply. An agent can use these files offline in a fresh checkout.

### Project documentation

Run `python3 .coast-eng-standards/checks/project_docs.py --deferred` to list declared deferrals and potential stubs from current code. No ticket system is required.

The installer generates a local [module and function reference](docs/project-documentation.md) in Markdown and JSON. Run `python3 .coast-eng-standards/checks/project_docs.py --write` after editing sources. A successful full verification also refreshes the files. Review them before sharing. Use the module guide and the working product to write user instructions.

### What the installer adds

| Where | What |
|---|---|
| `.coast-eng-standards/checks/` | The rules scanner and the other checks. |
| `.coast-eng-standards/rules/` | The priority rules, numbered task guides and license from the installed release. The installer maintains these files. |
| `.githooks/` | Three git hooks: `pre-commit`, `commit-msg` and `pre-push`. The installer sets `core.hooksPath` to this folder. |
| `.coast-eng-standards/hooks/claude-hook.py` and `.claude/settings.json` | The Claude Code session hooks (guard-rails for AI agents). |
| `.coast-eng-standards/config.json` | Your settings. See [Customize](#customize). |
| `.coast-eng-standards/ratchet-baseline.json` | The baselines: counts of problems the project already had. Duplicated code has none: every copy refuses. |
| `.coast-eng-standards/standards-version` | The release your project carries. |
| `docs/domain-rules.md` | Your project’s platform rules. The installer updates them when the source release stamp advances and saves local edits in a backup. |
| Linter and formatter configs | For example `.swiftlint.yml` or `eslint.config.mjs`. Only added when you do not have one. |
| `.claude/skills/` | Two writing guides that AI agents follow when they write documentation. You can switch them off. |
| `CLAUDE.md` | The Claude Code instructions, local rule imports and task index. |
| `AGENTS.md` | With `--codex`, the Codex instructions, local rule paths, task index and verification commands. |
| `.github/workflows/coast-eng-standards-main-check.yml` or `ci_scripts/ci_post_clone.sh` | Only with `--ci`: the template that runs the whole set of checks after each merge. See [Where the checks run](docs/where-the-checks-run.md). |

On a first install the installer also builds the project once and scans every tracked file for secrets. It stops if it finds a secret.

An existing project does not have to fix everything first. The installer counts the problems the project already has: build warnings, linter and formatter findings, scanner findings, and a missing test target. It writes those counts as a baseline with a deadline 90 days out. After that, a count may go down but never up. At the deadline, the check starts blocking.

## Update to a newer release

**Already using version 2 or 3?** Read the [version 4 migration steps](docs/options.md#upgrade-from-version-2-or-3) before installing. The project directory, environment prefix and scheduled commands change.

Claude Code checks for updates when a session starts and defers installation on a dirty or detached checkout. Codex users run the installer explicitly. Adopt a new major version with `--release`. The session reports new findings and applies the rules within the authorized task. Set `auto_update` to `false` in `.coast-eng-standards/config.json` to turn automatic updates off. See [Automatic updates](docs/options.md#automatic-updates).

To update by hand:

1. Run the installer from any installed release, naming the version you want: `latest` for the newest, or any version such as `1.9.1`.

   ```bash
   python3 ~/.cache/coast-standards/$v/enforcement/adopt.py /path/to/your/project --release latest
   ```

2. Review and commit the installation changes on the agreed branch.

What an update does:

- It replaces its own files and keeps files you edited.
- It keeps your settings in `.coast-eng-standards/config.json`.
- It lowers any baseline count that fell.
- When the release has newer platform rules, it replaces `docs/domain-rules.md`. If you had edited it, your copy is kept as `docs/domain-rules.v<release>.md`.
- It changes nothing when nothing changed.

Each project holds its own copy of the rules and checks, like a dependency. Every version is listed in [CHANGELOG.md](CHANGELOG.md).

## Customize

All settings live in one file in your project: **`.coast-eng-standards/config.json`**. The full list of settings is in [Options](docs/options.md).

### Create the settings file

The installer writes `.coast-eng-standards/config.json` on the first install.

| You run | What happens |
|---|---|
| `adopt.py <project>` at a terminal, first install | It asks three screens of on/off questions: the scanner rules, the steps of the pre-push hook, and the session hooks. Every answer defaults to on. Press Enter to take them all. |
| `adopt.py <project> --yes` | No questions. Everything is on. |
| `adopt.py <project> --init` | Asks the questions again on a project that is already installed, and writes the new answers. |
| `adopt.py <project> --owner "Pat Lee" --product "Example App" --org "Example Co"` | Records the names that refusal messages and the `CLAUDE.md` block use ("ask Pat Lee first"). Blank names read as "the builder" and "this project". |

After that, edit the file by hand. The next commit, push or agent action reads it. You do not need to re-run the installer.

### Switch something off

Add its name to the matching `off` list in `.coast-eng-standards/config.json`:

```json
{
  "rules": {"off": ["scrim-modal"]},
  "seats": {"off": ["gh-ruleset"]},
  "session_hooks": {"off": ["chained-cd"]},
  "linters": {"off": ["mypy"]},
  "writing_guides": {"off": ["write-a-guide"]}
}
```

| List | What it switches off | The names |
|---|---|---|
| `rules.off` | A scanner rule. | The id in a `FAIL` line, for example `:scrim-modal:`. |
| `seats.off` | A step of the pre-push hook. | `build`, `tests`, `lint`, `format`, `rules-scan`, `doc-comments`, `jscpd`, `own-checks`, `gh-ruleset` |
| `session_hooks.off` | A guard-rail for AI agents. | Listed in [Options](docs/options.md#settings-file). |
| `linters.off` | One linter or formatter. | Listed in [Options](docs/options.md#settings-file). |
| `writing_guides.off` | A writing guide for AI agents. Switch these off if you already have documentation instructions. | `write-developer-documentation`, `write-a-guide` |

A rule you switch off is counted as "switched off", never as enforced. Use a switch for something that does not apply to your project at all.

The same file also sets:

- `rules.severity`: lower a scanner rule to a baseline count or a warning.
- `rules.retired_words`: extra words the scanner refuses.
- `auto_update`: check for same-major updates when Claude Code starts (default `true`).
- `ratchet_days`: how far out a new baseline's deadline is (default 90).
- `full_checks.where`: run the whole set of checks inside the push (`push`, the default) or leave the build and the tests to a full run after the merge (`after-merge`). That run needs a runner you set up, or `nightly.py verify` by hand before a deploy.
- `own_checks`: the pieces and time limit of the check that runs when an AI agent ends its turn.
- `deploy`, `fixer`, `notify`: the [nightly deploy](docs/options.md#the-nightly-deploy), optional fixer and notifications. Use a dedicated clean checkout. The first check after upgrading from a version before 4.4.1 runs in full.

Details for each are in [Options](docs/options.md#settings-file).

### Excuse a check for a while

To skip one step of the pre-push hook until a date, add an entry to **`.coast-eng-standards/rules-exceptions.json`**:

```json
{
  "exceptions": [
    {"seat": "build", "reason": "the build needs env vars this checkout has not got",
     "who": "Pat Lee", "when": "2026-09-16", "until": "2026-09-30"}
  ]
}
```

- Every push prints who excused the step and why.
- After the `until` date, the step runs again.
- An entry with no `until` date is ignored.

The same file can also excuse one scanner rule on one file. See [Options](docs/options.md#exceptions-file).

### Who may change these files

`.coast-eng-standards/config.json`, `.coast-eng-standards/rules-exceptions.json` and the installed checks define what is enforced. A switch or an exception is always a person’s decision. Claude Code session hooks can refuse edits. Protect these files independently if you use [Codex or other editors](docs/ai-agents.md).

Follow the builder's explicit project requirements where they differ from a standard practice. Respect safety and authorization limits. A project decision gives no permission to edit governing checks or change the standards themselves.

## When a check stops you

A refusal prints one line: the check, the file and line, the rule, and what to do.

1. Fix what it names and commit again. This is the answer almost every time.
2. If a baseline count went down and the push still refuses, record the lower count. Then commit the updated baseline with your change. An AI agent may run this itself, because it can only lower counts.

   ```bash
   python3 ~/.cache/coast-standards/$v/enforcement/adopt.py /path/to/your/project --lower-baselines
   ```

3. If the check is wrong, stop. Tell the project's builder which step is wrong and why. Only a person can switch it off or excuse it (see [Customize](#customize)).

Never skip the hooks with `--no-verify`. More cases are in [When a check stops you](docs/when-a-check-stops-you.md).

## Read more

| Page | Read it when |
|---|---|
| [Quickstart](docs/quickstart.md) | You want it installed now. |
| [Options](docs/options.md) | You want the full list of settings, installer flags and files. |
| [How it works](docs/how-it-works.md) | You want to know what runs, and when. |
| [Where the checks run](docs/where-the-checks-run.md) | You want to know which machine runs each check, what it costs, or why a deploy did not happen. |
| [What gets checked](docs/what-gets-checked.md) | You want to know which mistakes it catches. |
| [When a check stops you](docs/when-a-check-stops-you.md) | Something was refused. |
| [Working with AI coding agents](docs/ai-agents.md) | You use Claude Code, Codex or another editor. |
| [FAQ](docs/faq.md) | You want short answers to common questions. |
| [The rules](rules/README.md) | You want to read the rules. Start with [`00-priority-rules.md`](rules/00-priority-rules.md): DRY is the rule above all others. |
| [Enforcement](enforcement/README.md) | You want the design of the checks. |
| [Developer guide](enforcement/DEVELOPER-GUIDE.md) | You work on the checks themselves: every mode, flag, file and format. |
| [Toolchain](enforcement/TOOLCHAIN.md) | You want the pinned tool versions. |
| [CONTRIBUTING.md](CONTRIBUTING.md) | You want to change a rule or a check. |

### What is in this repo

| Path | What it is |
|---|---|
| [`rules/`](rules/README.md) | The rules. `00-priority-rules.md` and the platform file are always loaded; the other numbered files are reference for one area each. `rules/types/` covers backend services and data/ML pipelines. `rules/platform/` holds one checkable rules file per platform, plus [`ai-features.md`](rules/platform/ai-features.md) for apps with AI features. Every rule names the check that enforces it. |
| [`enforcement/`](enforcement/README.md) | The checks: the rules scanner, the doc-comment check, the rule verifier, linter configs, git hooks, Claude Code hooks, and the installer `adopt.py`. |
| [`docs/`](docs/README.md) | The user documentation. |
| [`skills/adopt-coast-standards/`](skills/adopt-coast-standards/SKILL.md) | A skill that lets an AI agent run the install. |
| [`skills/write-developer-documentation/`](skills/write-developer-documentation/SKILL.md), [`skills/write-a-guide/`](skills/write-a-guide/SKILL.md) | The writing guides the installer adds to a project, unless switched off. You can also install them as personal Claude Code skills. |
| [`TEMPLATE-CLAUDE.md`](TEMPLATE-CLAUDE.md) | A starter block for a project's `CLAUDE.md`. |
| `CHECKS-VERSION` | The version. Every merge to `main` raises it, and every version is a git tag `v<number>`, a GitHub release, and a section in [CHANGELOG.md](CHANGELOG.md). |
| `.githooks/` | This repo's own pre-commit hook. Install it once per clone with `git config core.hooksPath .githooks`. |

## About Up Coast

Coast Engineering Standards comes out of [Up Coast](https://www.upcoastbuilders.ca), my social venture. Its main work is From Passion to Product, a free six-week live course on app strategy: how to work out what to build before anyone writes code, and how to lead an app's development if the writing is being done by a person you hired or by an AI. It is for people who are not in tech and building on their own, and for engineers who want the product skills that sit in front of the code.

The course is free. There are no dates for the next cohort yet, and the waitlist is at [upcoastbuilders.ca](https://www.upcoastbuilders.ca).

## License

Coast Engineering Standards is source-available under its own license, [LICENSE.md](LICENSE.md). It is not open source.

- You may use it, including in a business, to build and ship your own software.
- You may share it unchanged, with the notice kept.
- You may change the copies the installer puts in your project.
- You may not sell it, publish a changed version as the standards, or build a product or service whose main value comes from it.

Contributions are welcome and are covered by the same license.
