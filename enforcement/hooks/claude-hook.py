#!/usr/bin/env python3
"""claude-hook.py — the session layer's one entry point (enforcement task E2.1).

Every Claude Code hook in ``claude-settings.json`` runs this file with one
argument, the hook id::

    claude-hook.py <hook-id>        # the event's JSON arrives on stdin

It reads the event, decides, and exits: 0 lets the action through, 2 refuses
it with the reason on stderr. Design: ``enforcement/README.md`` §4.4 (the hook
table is the spec) and §7 decision 3. Stdlib only. No network. No model.

The hooks (each id is also a ``session:<id>`` reference a rule document can
name; ``verify_rules.py`` resolves it by finding the id in this file and in
``claude-settings.json``):

* ``governing-edit`` — PreToolUse on Edit|Write|MultiEdit|NotebookEdit.
  Refuses a path in the platform's GOVERNING class (``paths.json`` beside the
  scanner is the one table: the state dir with the checks and this hook in
  it, the git hooks dir, ``.github/**``, the rules documents, the linter
  configs), and the settings file with its ``.local`` twin (this layer's own
  wiring and the file that sits above it, which no path class names).
  Agents never edit the files that define their own checks.
* ``chained-cd`` — PreToolUse on Bash. Refuses a ``cd`` or ``pushd`` that is
  followed by another command: ``cd X && …``, ``cd X; …``, ``if cd X; then``,
  ``builtin cd X && …``, a ``cd`` line followed by more. A bare ``cd`` alone,
  or a ``cd`` as the last command, passes.
* ``infra-command`` — PreToolUse on Bash. Refuses the infrastructure
  programs (fly, flyctl, wrangler, cloudflared, terraform, tofu, pulumi,
  doctl, aws, gcloud, az, nsupdate) except their read-only forms, ``gh repo
  delete``, ``gh secret …``, ``gh variable …``, ``gh ruleset …``, and a
  mutating ``gh api`` (``-X`` DELETE|PUT|POST|PATCH, or ``-f``/``-F``/
  ``--input``, which make gh POST) on a repo, ruleset, secret, variable,
  hook, key, environment, deployment or branch-protection endpoint. A
  read-only form is one whose verb (among the first three words that are
  not options) is status, logs, list, ls, show, describe-…, get-…, plan,
  preview, validate, output, whoami, version and the like, with no
  mutating verb (deploy, destroy, delete, create, set, apply, rm, cp, …)
  beside it: ``fly status``, ``aws s3 ls``, ``terraform plan`` pass;
  ``fly deploy``, ``aws s3 rb``, ``terraform apply`` do not. ``dig`` and
  ``nslookup`` only read DNS and pass; the DNS writer is ``nsupdate``. The
  sentence: "this changes infrastructure — ask the builder in one line first"
  (the builder's name when the project's config gives one, E5.5).

* ``no-verify`` — PreToolUse on Bash. Refuses ``--no-verify`` in any git
  command, ``git commit -n`` (its short form) and ``-c core.hooksPath=…``.
* ``force-push`` — PreToolUse on Bash. Refuses ``git push`` with ``--force``,
  ``-f``, ``--force-with-lease``, ``--force-if-includes`` or a ``+refspec``.
* ``scan-at-commit`` — PreToolUse on Bash, only when the command runs
  ``git commit``. Runs ``check_rules.py --staged --platform <p>`` from the
  repo root; a red scan refuses the commit with the FAIL lines.
* ``scan-on-edit`` — PostToolUse on Edit|Write|MultiEdit. Runs
  ``check_rules.py --files <path>`` on the touched file. It cannot block
  (the edit already happened); it exits 2 with the findings on stderr
  because that is the only way the model sees them (see the doc quotes).
* ``unpushed-at-stop`` — Stop. Refuses to end the turn while
  ``git log <remote default branch>..HEAD`` is non-empty (a commit that is
  not on the remote's default branch, whatever its own branch or upstream
  says: a pushed work branch is a backup, not done) or the working tree
  holds changes to product source, with "merge it into <default> and push
  <default>". The default branch is ``refs/remotes/origin/HEAD``, else
  ``origin/main``, else ``origin/master``. A branch with no upstream is
  compared the same way. The refusal is said once per set of commits, so an
  integration session can hold commits until its single push.
  ``stop_hook_active: true`` → exit 0 (no loop); no remote default branch
  to compare with → exit 0 with a note.
* ``rules-at-start`` — SessionStart. First, when the config's ``auto_update`` is
  true (the default), self_update.py moves the project to the newest release of
  the standards and commits it, and its lines (what changed, what the new
  checks find, the sizing rule) open the output. It runs here and not as a
  hook of its own because the hooks of one event run in parallel, and the
  rules below must be read after the update. Then it prints, as context: the platform and
  project type from the state dir's platform file, the enforced/total number
  for the project's rules document (else the corpus TOTAL line), the
  review-only rules in one list, and the ratchet counts from the state dir's
  ratchet baseline. Always exits 0.

* ``own-checks-at-stop`` — PostToolUse on Edit|Write|MultiEdit|NotebookEdit, Stop and
  SubagentStop; it reads ``hook_event_name``. PostToolUse records the edited file for the
  session (``own_checks.py --touched``) and always passes. Stop and SubagentStop run
  ``own_checks.py --stop``: format, lint, types and the related tests on the files this session
  (on SubagentStop, this agent) changed, and its exit status and stderr are the hook's. It does
  not pass on ``stop_hook_active``: a turn this hook continued is checked again.
* ``full-run-once`` — PreToolUse on Bash. A whole test run or whole type check (``vitest`` or
  ``vitest run`` or ``jest`` with no file, ``related`` or ``--findRelatedTests``; ``tsc`` with
  ``--noEmit`` or ``-b`` and no file; ``pytest`` or ``python -m pytest|unittest`` with no path, ``-k``
  or node id; ``swift test`` without ``--filter``; ``xcodebuild test`` without ``-only-testing``;
  ``gradlew test`` without ``--tests``; ``npm|pnpm|yarn|bun [run] <script>`` whose script text is
  one of these, one level deep, with the arguments after ``--``; ``pre-push --full``) asks
  ``full_check.py may-run <kind>`` first, and its refusal (exit 2, the reason on stderr) is the
  hook's. Without full_check.py the hook passes.
* ``deploy-needs-ask`` — UserPromptSubmit and PreToolUse on Bash. UserPromptSubmit stores the
  ``prompt`` for the session in ``<git dir>/coast-eng-standards-gate/asks/<session_id>`` (the latest only) and
  passes. PreToolUse refuses a deploy command (the config's ``deploy.command``, a package script
  named deploy…, release… or publish…, ``fly deploy``, ``wrangler deploy|publish``, ``vercel
  --prod|deploy``, ``netlify deploy``, ``firebase deploy``, ``gcloud … deploy``, ``eas
  submit|update``, a fastlane release, deploy or beta lane, ``xcrun altool --upload-app``) unless
  the stored message holds one of ``deploy.ask_words`` as a whole word in any of its forms; no
  stored message is a refusal. A command that starts with one of the config's
  ``deploy.test_commands`` (the same program, the listed arguments first, more after them) passes
  without an ask: a server deploy that device testing needs, while the product has no test server.

A hook the project's config switches off (``session_hooks.off`` in the state
dir's ``config.json``, task E5.3) exits 0 with a one-line note on stderr and
does nothing; the config is GOVERNING, so only a person can write that.

How the Bash hooks read a command (E2.8, 2026-09-07). A backslash-newline
continuation is joined first. The text is then split, outside quotes, on
``&&``, ``||``, ``;``, ``|``, ``|&``, ``&`` and newlines, and the bodies of
``$(…)``, backticks, ``(…)`` subshells and ``{ …; }`` groups become commands
of their own. In each command every leading ``VAR=value`` and every wrapper
(sudo, env, time, timeout, nohup, nice, command, builtin, exec, xargs, npx,
``pnpm dlx``, ``bunx``, ``yarn dlx``, the shell keywords if/then/do/…) is
skipped to reach the program. The string a shell runs (``sh|bash|zsh -c
"…"``, ``eval …``) and the command after ``find … -exec`` are read the same
way, recursively. Each of these was a bypass that passed before.

The permission layer beside the hooks. ``claude-settings.json`` also
carries ``permissions.deny`` rules and ``"disableAllHooks": false``. The
permissions page (https://code.claude.com/docs/en/permissions, read
2026-09-07) is the source for the syntax: "A ``*`` in a Bash rule matches
any text, including spaces … A rule with no ``*`` matches one exact
command."; "A ``*`` can go anywhere in the rule: at the start, in the
middle, or at the end."; "A ``*`` at the end, with a space before it, also
matches the bare command … That holds only when the trailing ``*`` is the
rule's only wildcard."; "Deny and ask rules apply when any subcommand
matches them, including a command nested inside a subshell, a command
substitution, or a control-flow body"; "A deny or ask rule matches past any
leading assignment, so ``Bash(rm *)`` in deny still matches ``FOO=bar rm -rf
tmp/``."; "Rules are evaluated in order: deny, then ask, then allow."; "A
broad deny rule like ``Bash(aws *)`` blocks every matching call, including
calls that also match a narrower allow rule like ``Bash(aws s3 ls)``, so a
deny rule can't carry allowlist exceptions." — which is why the deny rules
name the mutating forms (``Bash(aws * delete*)``, ``Bash(fly deploy*)``)
and not the programs: the read-only forms must stay open. "Hook decisions
don't bypass permission rules … a matching deny rule blocks the call". The
hooks page: "Because the ``if`` filter is best-effort, use the permission
system rather than a hook to enforce a hard allow or deny." and, on
``disableAllHooks``: "a ``\"disableAllHooks\": false`` in a project's
``.claude/settings.json`` overrides a ``true`` in your user settings. To turn
hooks off for one run whatever the project's settings say, pass ``--settings
'{\"disableAllHooks\": true}'``". The settings page: lists such as
``permissions.deny`` "merge instead of overriding" across files, and
"Project local sits above shared project" — so ``.claude/settings.local.json``
is a governing file too (``ALWAYS_GOVERNING``).

Where things are:

* Every path this hook names comes from the layout table (``layout.json``
  beside the checks, read through ``layout.py``; task E5.1). The hook carries
  two names of its own before it has the table — the state dir and the
  environment prefix, the table's defaults — because the project's own
  config (``<state dir>/config.json``, written by ``adopt.py``; its
  ``layout`` key overrides the table) lives in the state dir.
* The checks resolve relative to this file first (``../checks/`` — the
  standards repo's layout, and the installed one when the session hook sits
  beside the checks), then the checks dir the project's layout names.
* The platform comes from the state dir's ``platform`` file (a one-line text
  file: the platform name, optionally followed by the project type letter —
  ``ios A``) or the ``<prefix>PLATFORM`` environment variable.
* The repo root is ``git rev-parse --show-toplevel`` from the event's ``cwd``.

What the primary source says (Anthropic's Claude Code hooks reference,
https://code.claude.com/docs/en/hooks — the address
https://docs.anthropic.com/en/docs/claude-code/hooks redirects there; read
2026-09-04). Nothing below claims a behaviour that page does not state:

* Input: "Command hooks receive JSON data via stdin and communicate results
  through exit codes, stdout, and stderr." PreToolUse "hooks receive
  ``tool_name``, ``tool_input``, and ``tool_use_id``"; for Bash
  ``tool_input.command`` is "The shell command to execute"; "For the file
  tools ``Write``, ``Edit``, and ``Read``, ``tool_input.file_path`` is always
  absolute". PostToolUse input "includes both ``tool_input`` … and
  ``tool_response``". Stop "hooks receive ``stop_hook_active``,
  ``last_assistant_message``, ``background_tasks``, and ``session_crons``. The
  ``stop_hook_active`` field is ``true`` when Claude Code is already
  continuing as a result of a stop hook. Check this value or process the
  transcript to avoid blocking on a condition that will never resolve."
  SessionStart hooks "receive ``source`` and optionally ``model``". UserPromptSubmit hooks receive
  the submitted text in ``prompt``. Inside a subagent every hook also receives ``agent_id`` and
  ``agent_type``; SubagentStop, like Stop, receives ``stop_hook_active`` and
  ``last_assistant_message``. Hooks of one event run in parallel; a hook that reaches its
  ``timeout`` is cancelled and does not block (600 s by default for a command hook).
* Settings schema: ``{"hooks": {"<Event>": [{"matcher": …, "hooks":
  [{"type": "command", "command": …}]}]}}``. Matcher: "``Bash`` matches only
  the Bash tool; ``Edit|Write`` and ``Edit, Write`` each match either tool
  exactly"; "``\"*\"``, ``\"\"``, or omitted — Match all". The ``if`` field:
  "Permission rule syntax to filter when this hook runs, such as
  ``\"Bash(git *)\"`` or ``\"Edit(*.ts)\"``. The hook command only runs if the
  tool call matches the pattern." and "``\"Bash(git *)\"`` runs when any
  subcommand of the Bash input matches ``git *``" — and the same page says
  the filter is best-effort prefix matching, so ``if: Bash(git commit *)``
  would never fire for ``git -C <dir> commit`` or ``git -c … commit``. The
  settings file therefore carries no ``if``: ``scan-at-commit`` reads the
  command itself and passes anything that is not a commit (2026-09-07).
  ``${CLAUDE_PROJECT_DIR}`` in a command is a documented path placeholder,
  also exported "as the environment variables ``CLAUDE_PROJECT_DIR`` …".
* Exit codes: "Exit code 2 is the way a hook signals 'stop, don't do this.'"
  Per event: PreToolUse — "Blocks the tool call"; Stop — "Prevents Claude
  from stopping, continues the conversation"; SubagentStop — "Prevents the
  subagent from stopping"; and "A hook that blocks by
  exiting 2 routes the same way as ``reason``: Claude receives the stderr
  message as the explanation for why it should continue"; PostToolUse —
  "Shows stderr to Claude; the tool already ran". "The blocking message is
  the reason from your JSON's blocking decision when it makes one, and your
  stderr text otherwise." On PreToolUse, "Claude sees the stderr message as
  the denial reason." Exit 0: "Stderr from a hook that exits 0 goes to the
  debug log only, never the transcript, and Claude never sees it. … To
  surface a warning to Claude from a ``PostToolUse`` … hook, exit 2 instead
  so Claude sees the stderr even though the tool already ran." — which is
  why ``scan-on-edit`` exits 2 with findings. "Without valid JSON on stdout,
  Claude Code treats exit code 1 as a non-blocking error and proceeds".
* SessionStart: on exit 0 "Claude Code adds plain-text stdout as context that
  Claude can see and act on" (SessionStart is one of the named exceptions);
  for SessionStart an exit-2 stderr is rendered as a hook error notice and
  "Claude doesn't see it, and the session … proceeds" — so
  ``rules-at-start`` prints to stdout and exits 0.
* Stop loop cap: "Claude Code overrides the hook and ends the turn after 8
  consecutive blocks."
"""

import json
import os
import re
import shlex
import subprocess
import sys

# The checks this hook imports must not leave __pycache__ in the project.
sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
# The two names carried before the table is at hand (see "Where things are"); a test proves they are its defaults.
ENV_PREFIX = "COAST_STANDARDS_"
STATE_DIR = os.environ.get(ENV_PREFIX + "STATE_DIR") or ".coast-eng-standards"
NOT_PRODUCT_SOURCE = {"git", "governing", "plans", "generated", "docs", "design_bundle"}
INFRA_PROGRAMS = {"fly", "flyctl", "wrangler", "cloudflared", "terraform", "tofu", "pulumi",
                  "doctl", "aws", "gcloud", "az", "nsupdate"}
INFRA_SENTENCE = "this changes infrastructure — ask {owner} in one line first"
# The read-only forms of the infrastructure programs: the verb sits among the first three words that
# are not options, and no mutating verb sits beside it. Everything else is refused.
INFRA_READ_ONLY_VERB = re.compile(r"^(status|logs?|version|help|whoami|ls|list|show|plan|preview|validate|output|graph"
                                  r"|providers|info|doctor|checks?|releases|history|tail|ping|dashboard|diff|search"
                                  r"|events|(describe|get|list|view)(-[\w-]+)?)$")
INFRA_MUTATING_VERB = re.compile(r"^(destroy|delete|deploy|create|set|unset|rm|rb|mb|cp|mv|sync|apply|put|update|launch"
                                 r"|remove|attach|detach|restart|start|stop|kill|suspend|resume|import|migrate|add|clone"
                                 r"|move|resize|extend|fork|upload|publish|push|write|patch|modify|terminate|reboot|rotate"
                                 r"|revoke|enable|disable|taint|untaint|refresh|new|init|login|logout|rename|register"
                                 r"|deregister|invoke|exec|ssh|sftp|console|up)(-[\w-]+)?$")
HELP_FLAGS = {"--version", "--help", "-h"}
GH_MUTATING_METHODS = {"DELETE", "PUT", "POST", "PATCH"}
GH_INFRA_ENDPOINT = re.compile(r"rulesets|secrets|/hooks|/variables|/protection|/keys|/environments|/deployments")
GH_RESOURCE_ENDPOINT = re.compile(r"^/?(repos/[^/]+/[^/]+/?|user/repos/?|orgs/[^/]+/repos/?)$")
# Words that stand before the program without being it. A wrapper runs its argument as the command.
COMMAND_WRAPPERS = {"sudo", "doas", "env", "time", "timeout", "nohup", "nice", "ionice", "stdbuf", "setsid", "flock",
                    "command", "builtin", "exec", "noglob", "nocorrect", "xargs", "npx", "bunx", "caffeinate", "watch"}
RUNNER_VERBS = {"npm": {"exec", "x"}, "pnpm": {"dlx", "exec"}, "yarn": {"dlx", "exec"}, "bun": {"x"}}
SHELL_KEYWORDS = {"if", "then", "elif", "else", "do", "while", "until", "!"}
SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "fish"}
# Wrapper options that take their value in the next token (sudo -u root, xargs -I {}, nice -n 10, npx -p pkg).
WRAPPER_OPTIONS_WITH_VALUE = {
    "sudo": {"-u", "-g", "-C", "-D", "-h", "-p", "-r", "-t", "-U", "--user", "--group", "--chdir"},
    "doas": {"-u", "-C"},
    "env": {"-C", "-u", "-S", "--chdir", "--unset", "--split-string"},
    "timeout": {"-k", "-s", "--kill-after", "--signal"},
    "nice": {"-n", "--adjustment"},
    "ionice": {"-c", "-n", "-p", "--class", "--classdata"},
    "xargs": {"-I", "-L", "-n", "-P", "-a", "-d", "-E", "-s", "--max-args", "--max-procs", "--max-lines",
              "--replace", "--delimiter", "--arg-file", "--max-chars"},
    "flock": {"-w", "-E", "--timeout", "--conflict-exit-code"},
    "npx": {"-p", "--package"},
    "bunx": {"-p", "--package"},
    "watch": {"-n", "-d", "--interval", "--differences"},
    "stdbuf": {"-i", "-o", "-e"},
}
DURATION = re.compile(r"^\d+(\.\d+)?[smhd]?$")
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
CD_PROGRAMS = {"cd", "pushd", "chdir"}
PASS, BLOCK = 0, 2


# ---------------------------------------------------------------- plumbing


def read_event():
    raw = sys.stdin.read()
    try:
        event = json.loads(raw) if raw.strip() else {}
    except ValueError:
        event = {}
    return event if isinstance(event, dict) else {}


def run(args, cwd=None, env=None):
    return subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True)


def repo_root(event):
    cwd = event.get("cwd") or os.getcwd()
    if not os.path.isdir(cwd):
        return None
    result = run(["git", "rev-parse", "--show-toplevel"], cwd=cwd)
    return result.stdout.strip() or None if result.returncode == 0 else None


def project_config_file(root):
    return os.path.join(root, STATE_DIR, "config.json")


def project_checks_dir(root):
    """The checks dir the project's own config names under ``layout``, or None (the default is beside this hook)."""
    try:
        with open(project_config_file(root), encoding="utf-8") as handle:
            own = json.load(handle)
        return (own.get("layout") or {}).get("checks_dir") or None
    except (OSError, ValueError, AttributeError):
        return None


def checks_dir(root):
    candidates = [os.path.join(HERE, "..", "checks")]
    own = project_checks_dir(root) if root else None
    if own:
        candidates.append(os.path.join(root, own))
    for candidate in candidates:
        if os.path.isfile(os.path.join(candidate, "check_rules.py")):
            return os.path.normpath(candidate)
    return None


def config_of(root):
    """The project's config (config.py beside the checks), the shipped defaults when no checks or no
    file is at hand, and None when the file refuses to load (the refusal is said on stderr)."""
    checks = checks_dir(root)
    if not checks:
        return None
    if checks not in sys.path:
        sys.path.insert(0, checks)
    try:
        import config  # noqa: E402  (beside the checks; one loader for everyone)
    except ImportError:
        return None
    try:
        return config.load(root)
    except config.ConfigError as error:
        sys.stderr.write(f"config: {error}\n")
        return None


def owner_name(root):
    """Who to ask: the builder's name from the config, else the general words."""
    table = config_of(root)
    name = ((table or {}).get("owner") or {}).get("name") if table else ""
    return name.strip() if isinstance(name, str) and name.strip() else "the builder"


def hook_is_off(hook_id, root):
    table = config_of(root)
    return bool(table) and hook_id in ((table.get("session_hooks") or {}).get("off") or [])


def layout_of(root):
    """The project's layout table (layout.py beside the checks), or None when no checks are at hand."""
    checks = checks_dir(root)
    if not checks:
        return None
    if checks not in sys.path:
        sys.path.insert(0, checks)
    try:
        import layout  # noqa: E402  (beside the checks; one table for everyone)
    except ImportError:
        return None
    return layout.load(root)


def platform_file(root):
    table = layout_of(root)
    return table.state_file("platform") if table else os.path.join(STATE_DIR, "platform")


def platform_of(root):
    """(platform, project type) from the state dir's platform file, else <prefix>PLATFORM; either may be None."""
    if root:
        try:
            with open(os.path.join(root, platform_file(root)), encoding="utf-8") as handle:
                words = handle.readline().split()
            if words:
                return words[0], (words[1] if len(words) > 1 else None)
        except OSError:
            pass
    return os.environ.get(ENV_PREFIX + "PLATFORM") or None, None


def scanner_module(checks):
    if checks not in sys.path:
        sys.path.insert(0, checks)
    import check_rules  # noqa: E402  (the scanner beside these hooks; one PathClasses for everyone)
    return check_rules


def path_classes(checks, platform):
    """[PathClasses] — the platform's table (with the project's override) or, platform unknown, every table."""
    scanner = scanner_module(checks)
    with open(os.path.join(checks, "paths.json"), encoding="utf-8") as handle:
        tables = json.load(handle)["platforms"]
    if platform in tables:
        return [scanner.load_tables(platform, None)[1]]
    return [scanner.PathClasses(table) for table in tables.values()]


def relative_to_root(path, root):
    """The repo-relative path with forward slashes, or None when the path is outside the repo."""
    if not path or not root:
        return None
    path = path.replace("\\", "/")
    rel = os.path.relpath(os.path.realpath(path), os.path.realpath(root))
    return None if rel == ".." or rel.startswith("../") else rel.replace(os.sep, "/")


def edited_path(event):
    tool_input = event.get("tool_input") or {}
    return tool_input.get("file_path") or tool_input.get("notebook_path")


def command_of(event):
    return (event.get("tool_input") or {}).get("command") or ""


def segments(command):
    """The simple commands in the text, in order: split outside quotes on the shell's separators, with the
    bodies of $(…), backticks, (…) subshells and { …; } groups as commands of their own. A backslash-newline
    continuation is joined first. Inside double quotes only $(…) and backticks split (they still run)."""
    command = re.sub(r"\\\r?\n\s*", " ", command)
    parts, current, quote, index, open_substitutions = [], [], None, 0, []

    def cut():
        parts.append("".join(current))
        current.clear()

    while index < len(command):
        char = command[index]
        pair = command[index:index + 2]
        if quote == "'":
            current.append(char)
            if char == "'":
                quote = None
            index += 1
            continue
        if char == "\\" and index + 1 < len(command):
            current.append(char)
            current.append(command[index + 1])
            index += 2
            continue
        if pair == "$(":
            cut()
            open_substitutions.append(("$(", quote))
            quote = None
            index += 2
            continue
        if char == "`":
            cut()
            if open_substitutions and open_substitutions[-1][0] == "`":
                quote = open_substitutions.pop()[1]
            else:
                open_substitutions.append(("`", quote))
                quote = None
            index += 1
            continue
        if quote == '"':
            current.append(char)
            if char == '"':
                quote = None
            index += 1
            continue
        if char in "'\"":
            quote = char
            current.append(char)
            index += 1
            continue
        if char == ")":
            cut()
            if open_substitutions and open_substitutions[-1][0] == "$(":
                quote = open_substitutions.pop()[1]
            index += 1
            continue
        if pair in ("&&", "||", "|&"):
            cut()
            index += 2
            continue
        if char in ";|&\n(":
            cut()
            index += 1
            continue
        if char == "{" and (index + 1 == len(command) or command[index + 1].isspace()):
            cut()
            index += 1
            continue
        if char == "}" and not "".join(current).strip():
            index += 1
            continue
        current.append(char)
        index += 1
    cut()
    return [part.strip() for part in parts if part.strip()]


def words(segment):
    try:
        return shlex.split(segment, posix=True)
    except ValueError:
        return segment.split()


def program_and_args(tokens):
    """The program actually run (basename; every leading VAR=value, wrapper and shell keyword skipped) and
    its arguments. A wrapper's own options are skipped too, with the value of the ones that take one."""
    index = 0
    while index < len(tokens):
        token = tokens[index]
        name = os.path.basename(token)
        if "@" in name[1:]:
            name = name[:name.index("@", 1)]   # npx wrangler@3, pnpm dlx wrangler@latest: the version is not the program
        if not token or ASSIGNMENT.match(token) or name in SHELL_KEYWORDS:
            index += 1
            continue
        runner = name in RUNNER_VERBS and index + 1 < len(tokens) and tokens[index + 1] in RUNNER_VERBS[name]
        if name not in COMMAND_WRAPPERS and not runner:
            return name, tokens[index + 1:]
        index += 2 if runner else 1
        takes_value = WRAPPER_OPTIONS_WITH_VALUE.get(name, set())
        while index < len(tokens):
            option = tokens[index]
            if option in takes_value:
                index += 2
            elif option.startswith("-") and option != "-" or ASSIGNMENT.match(option):
                index += 1
            elif name == "timeout" and DURATION.match(option):
                index += 1
            else:
                break
    return "", []


def shell_bodies(program, args):
    """The command strings a shell segment runs: the argument of `sh -c` (any -c cluster: -ec, -lc), or eval's words."""
    if program == "eval":
        return [" ".join(args)]
    if program == "find":
        bodies, index = [], 0
        while index < len(args):
            if args[index] in ("-exec", "-execdir", "-ok", "-okdir"):
                body = []
                index += 1
                while index < len(args) and args[index] not in (";", "+"):
                    body.append(args[index])
                    index += 1
                bodies.append(shlex.join(body))
            index += 1
        return bodies
    if program not in SHELLS:
        return []
    for index, token in enumerate(args[:-1]):
        if token == "--":
            break
        if re.fullmatch(r"-[a-zA-Z]*c[a-zA-Z]*", token):
            return [args[index + 1]]
    return []


def commands(command, depth=0):
    """Every simple command in the text as (segment, program, args), the strings a shell runs included."""
    for segment in segments(command):
        program, args = program_and_args(words(segment))
        yield segment, program, args
        if depth < 4:
            for body in shell_bodies(program, args):
                yield from commands(body, depth + 1)


def git_subcommand(args):
    """The git subcommand and everything after it, skipping git's own options (-C dir, -c key=value, --flag)."""
    index = 0
    while index < len(args):
        token = args[index]
        if token in ("-C", "-c", "--git-dir", "--work-tree", "--namespace"):
            index += 2
            continue
        if token.startswith("-"):
            index += 1
            continue
        return token, args[index + 1:]
    return "", []


def refuse(*lines):
    sys.stderr.write("\n".join(lines).rstrip() + "\n")
    return BLOCK


def scanner_lines(output):
    return [line for line in output.splitlines() if line and not line.startswith("{")]


# ---------------------------------------------------------------- the hooks


def governing_edit(event):
    path = edited_path(event)
    root = repo_root(event)
    rel = relative_to_root(path, root)
    if rel is None:
        return PASS
    table = layout_of(root)
    always = (table["settings_file"], table.settings_local_file) if table else ()
    governed = rel in always
    checks = checks_dir(root)
    if not governed and checks:
        os.chdir(root)
        platform, _ = platform_of(root)
        governed = any(classes.classify(rel) == "governing" for classes in path_classes(checks, platform))
    if not governed:
        return PASS
    return refuse(f"governing-edit: {rel} defines the checks (a governing file). Agents never edit the files "
                  f"that define their own checks — say what needs to change and ask {owner_name(root)} to change it.")


def chained_cd(event):
    found = list(commands(command_of(event)))
    chained = any(program in CD_PROGRAMS for _, program, _ in found[:-1])
    if not chained:
        return PASS
    return refuse("chained-cd: a `cd X && …` chain is not an atomic command. Run one command with absolute "
                  "paths instead (`git -C <dir> …`, `make -C <dir>`, or the full path); a bare `cd` alone is fine.")


def gh_is_infrastructure(args):
    sub, rest = (args[0], args[1:]) if args else ("", [])
    if sub == "repo" and rest[:1] == ["delete"]:
        return True
    if sub in ("secret", "variable", "ruleset"):
        return True
    if sub != "api":
        return False
    method, mutating, endpoint = "GET", False, ""
    index = 0
    while index < len(rest):
        token = rest[index]
        if token in ("-X", "--method"):
            method = rest[index + 1].upper() if index + 1 < len(rest) else method
            index += 2
            continue
        if token.startswith("-X") or token.startswith("--method="):
            method = token.split("=", 1)[-1] if "=" in token else token[2:]
            method = method.upper()
        elif token in ("-f", "-F", "--field", "--raw-field", "--input") or token.startswith(("--field=", "--raw-field=", "--input=")):
            mutating = True
            if "=" not in token:
                index += 1
        elif token.startswith("-"):
            pass
        elif not endpoint:
            endpoint = token
        index += 1
    mutating = mutating or method in GH_MUTATING_METHODS
    return mutating and bool(GH_INFRA_ENDPOINT.search(endpoint) or GH_RESOURCE_ENDPOINT.match(endpoint))


def infra_read_only(args):
    """True for a read-only form: a read-only verb among the first three non-option words, no mutating verb beside it."""
    plain = [token for token in args if not token.startswith("-")]
    if not plain:
        return not args or bool(set(args) & HELP_FLAGS)
    head = plain[:3]
    return (any(INFRA_READ_ONLY_VERB.match(word) for word in head)
            and not any(INFRA_MUTATING_VERB.match(word) for word in head))


def infra_command(event):
    for segment, program, args in commands(command_of(event)):
        infra = program in INFRA_PROGRAMS and not infra_read_only(args)
        if infra or (program == "gh" and gh_is_infrastructure(args)):
            sentence = INFRA_SENTENCE.format(owner=owner_name(repo_root(event)))
            return refuse(f"infra-command: `{segment.strip()}` — {sentence}. Read-only forms pass (status, "
                          "logs, list, show, describe, get, plan, preview, validate, output, whoami, version); "
                          "creating, changing or destroying anything does not without that word.")
    return PASS


def no_verify(event):
    for _, program, args in commands(command_of(event)):
        if program != "git":
            continue
        sub, rest = git_subcommand(args)
        bypass = any(token.startswith("--no-verif") for token in args)   # git accepts any unique prefix
        bypass = bypass or any(token.lower().startswith("core.hookspath=") for token in args)   # keys are case-insensitive
        if sub == "config" and any(token.lower() == "core.hookspath" or token.lower().startswith("core.hookspath=") for token in rest):
            bypass = True   # pointing the hooks path elsewhere (or unsetting it) is the same switch by another route
        if sub == "commit":
            bypass = bypass or any(re.fullmatch(r"-[a-zA-Z]*n[a-zA-Z]*", token) for token in rest)
        if bypass:
            return refuse("no-verify: the hooks are the gate. Fix what they report and run the command again "
                          "without --no-verify (git commit -n is the same switch).")
    return PASS


def force_push(event):
    for _, program, args in commands(command_of(event)):
        if program != "git":
            continue
        sub, rest = git_subcommand(args)
        if sub != "push":
            continue
        for token in rest:
            forced = (token in ("--force", "-f", "--force-if-includes") or token.startswith("--force-with-lease")
                      or re.fullmatch(r"-[a-zA-Z]*f[a-zA-Z]*", token) or (token.startswith("+") and len(token) > 1))
            if forced:
                return refuse("force-push: a force push rewrites history the remote already shares. Push a new "
                              f"commit instead; if a branch truly needs rewriting, ask {owner_name(repo_root(event))} in one line first.")
    return PASS


def git_commit_directories(command):
    """One entry per `git commit` in the command: the directory git was pointed at with -C, else None."""
    found = []
    for _, program, args in commands(command):
        if program != "git" or git_subcommand(args)[0] != "commit":
            continue
        directory = None
        for index, token in enumerate(args[:-1]):
            if token == "-C":
                directory = os.path.join(directory, args[index + 1]) if directory else args[index + 1]
        found.append(directory)
    return found


def runs_git_commit(command):
    return bool(git_commit_directories(command))


def scan_at_commit(event):
    directories = git_commit_directories(command_of(event))
    if not directories:
        return PASS
    # A commit pointed at another repository (`git -C <dir> commit`) is that repository's business:
    # its own installed checks scan it, and a repository with none is not scanned by ours.
    root = repo_root(event)
    target = directories[-1]
    checks = checks_dir(root)
    if target:
        base = event.get("cwd") or os.getcwd()
        try:
            pointed = run(["git", "rev-parse", "--show-toplevel"], cwd=os.path.join(base, os.path.expanduser(target)))
        except OSError:
            return PASS   # the directory does not exist; git will say so itself
        pointed_root = pointed.stdout.strip() if pointed.returncode == 0 else None
        if pointed_root and os.path.realpath(pointed_root) != os.path.realpath(root or ""):
            root = pointed_root
            table = layout_of(root)
            checks = os.path.join(root, table["checks_dir"]) if table else None
            if not checks or not os.path.isfile(os.path.join(checks, "check_rules.py")):
                return PASS
    if not root or not checks:
        return PASS
    platform, _ = platform_of(root)
    if not platform:
        sys.stderr.write(f"scan-at-commit: the platform is not known ({platform_file(root)} missing, {ENV_PREFIX}PLATFORM unset) "
                         "— the staged diff was not scanned.\n")
        return PASS
    result = run([sys.executable, os.path.join(checks, "check_rules.py"), "--staged", "--platform", platform], cwd=root)
    if result.returncode == 0:
        return PASS
    return refuse(*scanner_lines(result.stdout), result.stderr.strip(),
                  "scan-at-commit: the scanner refuses this commit — fix the lines above, stage the fix, and commit again.")


def scan_on_edit(event):
    root = repo_root(event)
    checks = checks_dir(root)
    rel = relative_to_root(edited_path(event), root)
    if rel is None or not checks or not os.path.isfile(os.path.join(root, rel)):
        return PASS
    platform, _ = platform_of(root)
    if not platform:
        return PASS
    result = run([sys.executable, os.path.join(checks, "check_rules.py"), "--files", rel, "--platform", platform], cwd=root)
    if result.returncode == 0:
        return PASS
    return refuse(*scanner_lines(result.stdout), result.stderr.strip(),
                  f"scan-on-edit: the scanner found these after the edit to {rel} — fix them before committing "
                  "(the edit itself already happened; nothing was blocked).")


def status_paths(root):
    paths = []
    for line in run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=root).stdout.splitlines():
        if len(line) > 3:
            paths.append(line[3:].split(" -> ")[-1].strip().strip('"'))
    return paths


def remote_default_ref(root):
    """The remote default branch as a ref name such as ``origin/main``, or None when there is none."""
    head = run(["git", "symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD"], cwd=root)
    candidates = ([head.stdout.strip()] if head.returncode == 0 and head.stdout.strip() else []) + [
        "origin/main", "origin/master"]
    for ref in candidates:
        if run(["git", "rev-parse", "--verify", "-q", f"refs/remotes/{ref}"], cwd=root).returncode == 0:
            return ref
    return None


def unpushed_at_stop(event):
    if event.get("stop_hook_active"):
        return PASS
    root = repo_root(event)
    if not root:
        return PASS
    default_ref = remote_default_ref(root)
    if not default_ref:
        print("unpushed-at-stop: there is no remote default branch to compare with (no origin/main), so nothing "
              "can be checked — add the remote and push the default branch when the work is ready to leave this machine.")
        return PASS
    default = default_ref.split("/", 1)[1]
    ahead = run(["git", "log", "--oneline", f"{default_ref}..HEAD"], cwd=root)
    ahead_lines = [line for line in ahead.stdout.splitlines() if line.strip()] if ahead.returncode == 0 else []
    changed = status_paths(root)
    checks = checks_dir(root)
    platform, _ = platform_of(root)
    if checks and changed:
        os.chdir(root)
        tables = path_classes(checks, platform)
        changed = [p for p in changed if any(classes.classify(p) not in NOT_PRODUCT_SOURCE for classes in tables)]
    if not ahead_lines and not changed:
        return PASS
    if ahead_lines and not changed and unpushed_already_said(event, root, default_ref):
        # Said once per set of commits: an integration session holds its commits for
        # hours and pushes once at the end, and a refusal at every turn in between
        # only makes it push early and queue behind every other session's gate.
        print(f"unpushed-at-stop: {len(ahead_lines)} commit(s) are still not on {default_ref} "
              f"(said once; merge into {default} and push {default} before the session ends).")
        return PASS
    lines = [f"unpushed-at-stop: merge into {default} and push {default} before finishing."]
    if ahead_lines:
        lines.append(f"{len(ahead_lines)} commit(s) are not on {default_ref}: " + "; ".join(ahead_lines[:5]))
        lines.append(f"A work branch that is pushed does not count: the work is finished only when it is on {default}.")
    if changed:
        lines.append("uncommitted changes to product source: " + ", ".join(changed[:10]))
    lines.append(f"Commit what is finished, merge it into {default}, push {default} (every session's work ends "
                 "merged and pushed in the same session), then finish.")
    return refuse(*lines)


def unpushed_already_said(event, root, upstream):
    """Whether this session was already refused for exactly these unpushed commits
    (same HEAD, same upstream). Records the refusal otherwise. The record lives in
    the repository's own git directory, so it is per worktree and never committed."""
    head = run(["git", "rev-parse", "HEAD"], cwd=root).stdout.strip()
    git_dir = run(["git", "rev-parse", "--absolute-git-dir"], cwd=root).stdout.strip()
    if not head or not git_dir:
        return False
    key = f"{event.get('session_id') or 'session'} {head} {upstream}"
    marker = os.path.join(git_dir, "coast-eng-standards-unpushed-said")
    try:
        with open(marker, encoding="utf-8") as handle:
            if handle.read().strip() == key:
                return True
    except OSError:
        pass
    try:
        with open(marker, "w", encoding="utf-8") as handle:
            handle.write(key + "\n")
    except OSError:
        pass
    return False


# ---------------------------------------------------------------- the team model: own checks, whole runs, deploys


def checks_script(root, name):
    """The named script in the project's checks folder, or None."""
    checks = checks_dir(root) if root else None
    path = os.path.join(checks, name) if checks else None
    return path if path and os.path.isfile(path) else None


def own_checks_at_stop(event):
    """PostToolUse (the edit tools): record the file this session touched, and pass. Stop and SubagentStop:
    own_checks.py --stop decides, and its exit status and stderr are the hook's."""
    root = repo_root(event)
    script = checks_script(root, "own_checks.py")
    if not script:
        return PASS
    entry = "--touched" if event.get("hook_event_name") == "PostToolUse" else "--stop"
    done = subprocess.run([sys.executable, script, entry], input=json.dumps(event), cwd=root, capture_output=True, text=True)
    if entry == "--touched":
        return PASS
    sys.stdout.write(done.stdout)
    sys.stderr.write(done.stderr)
    return BLOCK if done.returncode == BLOCK else PASS


def positionals(args, takes_value=()):
    """The arguments that are not options (nor the value of an option that takes one); all after `--`."""
    found, index = [], 0
    while index < len(args):
        token = args[index]
        if token == "--":
            found += args[index + 1:]
            break
        if token in takes_value:
            index += 2
            continue
        if not token.startswith("-"):
            found.append(token)
        index += 1
    return found


VITEST_VALUE_OPTIONS = {"--reporter", "--config", "-c", "--project", "--root", "-r", "--dir", "--environment", "--pool",
                        "--shard", "-t", "--testNamePattern", "--mode", "--outputFile"}
JEST_VALUE_OPTIONS = {"--config", "-c", "--reporters", "-t", "--testNamePattern", "--maxWorkers", "-w", "--shard",
                      "--selectProjects", "--testTimeout", "--outputFile", "--rootDir"}
PYTEST_VALUE_OPTIONS = {"-c", "-p", "--rootdir", "-o", "--maxfail", "-n", "--durations", "-W", "--tb", "-r", "--junitxml",
                        "--junit-xml", "--cov", "--basetemp", "--confcutdir", "-m", "--log-level", "--timeout", "--ignore",
                        "--deselect", "--cov-report"}
UNITTEST_DISCOVER_VALUE_OPTIONS = {"-s", "--start-directory", "-p", "--pattern", "-t", "--top-level-directory", "-k"}
TS_SOURCE = re.compile(r"\.(ts|tsx|mts|cts|js|jsx|mjs|cjs)$")
PACKAGE_RUNNERS = {"npm", "pnpm", "yarn", "bun"}


def package_script(args):
    """(script name, the arguments the script is given) of `npm|pnpm|yarn|bun [run] <script> …`; (None, [])."""
    if not args:
        return None, []
    if args[0] in ("run", "run-script"):
        args = args[1:]
    if not args or args[0].startswith("-"):
        return None, []
    name, rest = args[0], args[1:]
    if "--" in rest:
        return name, rest[rest.index("--") + 1:]
    return name, [token for token in rest if not token.startswith("-")]


def package_scripts(root):
    try:
        with open(os.path.join(root, "package.json"), encoding="utf-8") as handle:
            scripts = json.load(handle).get("scripts") or {}
        return scripts if isinstance(scripts, dict) else {}
    except (OSError, ValueError, AttributeError):
        return {}


def whole_run_kinds(program, args, root, depth=0):
    """The whole runs ('tests', 'types') this one command is: a test run or a type check with nothing
    narrowing it to some files, tests or modules."""
    if program == "vitest":
        rest = positionals(args, VITEST_VALUE_OPTIONS)
        if rest[:1] in (["run"], ["watch"], ["dev"]):
            rest = rest[1:]
        scoped = rest or "related" in args or any(token.startswith("--findRelatedTests") for token in args)
        return [] if scoped else ["tests"]
    if program == "jest":
        scoped = (positionals(args, JEST_VALUE_OPTIONS)
                  or any(token.startswith(("--findRelatedTests", "--testPathPattern", "--runTestsByPath")) for token in args))
        return [] if scoped else ["tests"]
    if program == "tsc":
        checks_types = any(token in ("--noEmit", "-b", "--build") for token in args)
        return ["types"] if checks_types and not any(TS_SOURCE.search(token) for token in positionals(args)) else []
    if program in ("pytest", "py.test"):
        scoped = positionals(args, PYTEST_VALUE_OPTIONS) or any(token.startswith("-k") for token in args)
        return [] if scoped else ["tests"]
    if re.fullmatch(r"python[0-9.]*", program) and "-m" in args[:-1]:
        module, rest = args[args.index("-m") + 1], args[args.index("-m") + 2:]
        if module == "pytest":
            return whole_run_kinds("pytest", rest, root, depth)
        if module == "unittest":
            named = positionals(rest, UNITTEST_DISCOVER_VALUE_OPTIONS)
            return ["tests"] if named in ([], ["discover"]) and "-k" not in rest else []
        return []
    if program == "swift":
        return ["tests"] if args[:1] == ["test"] and not any(token.startswith("--filter") for token in args) else []
    if program == "xcodebuild":
        testing = any(token in ("test", "test-without-building") for token in args)
        return ["tests"] if testing and not any(token.startswith("-only-testing") for token in args) else []
    if program in ("gradlew", "gradle"):
        return ["tests"] if "test" in args and not any(token.startswith("--tests") for token in args) else []
    if program in PACKAGE_RUNNERS and depth == 0:
        name, extra = package_script(args)
        text = package_scripts(root).get(name) if name else None
        if not isinstance(text, str):
            return []
        found = list(commands(text))
        kinds = []
        for index, (_, inner, inner_args) in enumerate(found):
            given = inner_args + extra if index == len(found) - 1 else inner_args
            kinds += [kind for kind in whole_run_kinds(inner, given, root, depth + 1) if kind not in kinds]
        return kinds
    hook = args[0] if program in SHELLS and args else (program if program == "pre-push" else "")
    if os.path.basename(hook) == "pre-push" and "--full" in args:
        return ["tests", "types"]
    return []


def full_run_once(event):
    """A whole test run or type check asks full_check.py may-run <kind> first; its refusal is the hook's."""
    root = repo_root(event)
    script = checks_script(root, "full_check.py")
    if not script:
        return PASS
    kinds = []
    for _, program, args in commands(command_of(event)):
        kinds += [kind for kind in whole_run_kinds(program, args, root) if kind not in kinds]
    for kind in kinds:
        done = subprocess.run([sys.executable, script, "may-run", kind], cwd=root, capture_output=True, text=True)
        if done.returncode == BLOCK:
            return refuse(done.stderr.strip() or f"full-run-once: a whole {kind} run is already on record for this commit.")
    return PASS


DEPLOY_SENTENCE = ("deploy-needs-ask: nothing is deployed unless the builder asks for it in their own message, or the "
                   "nightly run does it, or the command is one of the project's listed test deploys "
                   "(deploy.test_commands). Merge to the default branch and stop there; say in one line that the work "
                   "is merged and not deployed.")
DEPLOY_SCRIPT = re.compile(r"^(deploy|release|publish)")
FASTLANE_DEPLOY_LANES = {"release", "deploy", "beta"}


def ask_pattern(word):
    """A whole word of the builder's message, its forms included: deploy, deploys, deployed, deploying;
    release, released, releasing; ship, ships, shipped, shipping. Several words match as a phrase."""
    parts = word.strip().lower().split()
    if len(parts) > 1:
        return re.compile(r"\b" + r"\s+".join(re.escape(part) for part in parts) + r"\b", re.IGNORECASE)
    word = parts[0]
    if word.endswith("e"):
        return re.compile(rf"\b{re.escape(word[:-1])}(?:e|es|ed|ing)\b", re.IGNORECASE)
    return re.compile(rf"\b{re.escape(word)}{re.escape(word[-1])}?(?:s|es|ed|ing)?\b", re.IGNORECASE)


# Words that turn an ask word into its opposite when they come just before it ("do not deploy",
# "don't ship this yet", "without releasing"), and nouns that make it no ask at all ("release notes").
NEGATIONS = {"not", "don't", "dont", "do't", "never", "no", "without", "nor", "won't", "wont", "shouldn't",
             "shouldnt", "can't", "cant", "cannot", "stop", "hold", "skip", "avoid"}
ASK_NOUNS = {"notes", "note", "branch", "candidate", "date", "plan", "schedule", "process", "pipeline", "log"}


def asks_for_deploy(prompt, ask_words):
    """True when the builder's message asks to deploy: an ask word that no negation in the four
    words before it turns around and that no noun after it makes a name ("release notes")."""
    text = prompt.replace("\u2019", "'")
    for word in ask_words:
        if not word.strip():
            continue
        for match in ask_pattern(word).finditer(text):
            before = re.findall(r"[a-z']+", text[:match.start()].lower())[-4:]
            after = re.findall(r"[a-z']+", text[match.end():].lower())[:1]
            if set(before) & NEGATIONS or set(after) & ASK_NOUNS:
                continue
            return True
    return False


FLY_VALUE_FLAGS = {"-a", "--app", "-c", "--config", "-t", "--access-token", "-o", "--org", "-r", "--region"}


def fly_subcommand(args):
    """The fly command's subcommand: its first word that is neither a flag nor a flag's value, so
    `fly -a my-app deploy` deploys and `fly tokens create deploy` (a token's kind) does not."""
    for index, token in enumerate(args):
        if token.startswith("-") or (index and args[index - 1] in FLY_VALUE_FLAGS):
            continue
        return token
    return None


def is_deploy(program, args, configured):
    """Whether one command deploys: the project's deploy.command (program and first arguments), a package
    script named deploy…, release… or publish…, or a deploy program's deploying form."""
    plain = [token for token in args if not token.startswith("-")]
    if configured:
        own_program, own_args = configured
        if program == own_program and args[:len(own_args[:2])] == own_args[:2]:
            return True
    if program in PACKAGE_RUNNERS:
        name, _ = package_script(args)
        return bool(name and DEPLOY_SCRIPT.match(name))
    if program in ("fly", "flyctl"):
        return fly_subcommand(args) == "deploy"
    if program == "wrangler":
        return bool({"deploy", "publish"} & set(plain[:3]))
    if program == "vercel":
        return "--prod" in args or plain[:1] == ["deploy"]
    if program in ("netlify", "firebase"):
        return plain[:1] == ["deploy"]
    if program == "gcloud":
        return "deploy" in plain
    if program == "eas":
        return plain[:1] in (["submit"], ["update"])
    if program == "fastlane":
        return bool(FASTLANE_DEPLOY_LANES & set(plain))
    if program == "xcrun":
        return plain[:1] == ["altool"] and "--upload-app" in args
    return False


def test_deploy_commands(deploy):
    """The commands the owner lists in deploy.test_commands, each as (program, args); none when the key is
    missing, empty or holds no command."""
    parsed = [program_and_args(words(text)) for text in deploy.get("test_commands") or [] if str(text).strip()]
    return [command for command in parsed if command[0]]


def is_listed_test_deploy(program, args, listed):
    """Whether one command is a listed test deploy: the same program, and its arguments start with every
    argument of the listed command (extra arguments after them are fine)."""
    return any(program == own_program and args[:len(own_args)] == own_args for own_program, own_args in listed)


def asks_folder(root):
    git_dir = run(["git", "rev-parse", "--absolute-git-dir"], cwd=root).stdout.strip()
    return os.path.join(git_dir, "coast-eng-standards-gate", "asks") if git_dir else None


def deploy_needs_ask(event):
    """UserPromptSubmit: keep the builder's latest message for this session. PreToolUse (Bash): a deploy
    command passes only when that message asks for one."""
    root = repo_root(event)
    folder = asks_folder(root) if root else None
    if not folder:
        return PASS
    ask_file = os.path.join(folder, re.sub(r"[^A-Za-z0-9._-]", "_", str(event.get("session_id") or "session")))
    if event.get("hook_event_name") == "UserPromptSubmit":
        os.makedirs(folder, exist_ok=True)
        with open(ask_file, "w", encoding="utf-8") as handle:
            handle.write(str(event.get("prompt") or ""))
        return PASS
    table = config_of(root) or {}
    deploy = table.get("deploy") or {}
    own = (deploy.get("command") or "").strip()
    configured = program_and_args(words(own)) if own else None
    listed = test_deploy_commands(deploy)
    for segment, program, args in commands(command_of(event)):
        if is_listed_test_deploy(program, args, listed) or not is_deploy(program, args, configured):
            continue
        try:
            with open(ask_file, encoding="utf-8") as handle:
                prompt = handle.read()
        except OSError:
            prompt = None
        if prompt is not None and asks_for_deploy(prompt, deploy.get("ask_words") or []):
            return PASS
        return refuse(f"`{segment.strip()}` — {DEPLOY_SENTENCE}")
    return PASS


def number_labels(checks):
    """(current label, every label ever used) from vocabulary.json in the checks folder; defaults when it is missing."""
    try:
        with open(os.path.join(checks, "vocabulary.json"), encoding="utf-8") as handle:
            entry = json.load(handle)["number"]
        return entry["label"], [entry["label"]] + list(entry.get("retired", []))
    except (OSError, ValueError, KeyError, TypeError):
        return "enforced by a check", ["enforced by a check", "held by a machine"]


def rules_number_from_claude_md(root, checks, table):
    """The number adopt.py wrote into the context file's block (the verifier itself stays in the standards repo)."""
    label, known = number_labels(checks)
    context, document = table["context_file"], table["rules_document"]
    try:
        with open(os.path.join(root, context), encoding="utf-8") as handle:
            text = handle.read()
    except OSError:
        return f"rules {label}: unknown (no {context} block — run adopt.py)"
    any_label = "|".join(re.escape(name) for name in known)
    match = re.search(r"Rules (?:" + any_label + r"): (\d+) of (\d+)\*\*\s+in that document(?:\s*\([^)]*switched off[^)]*\))?\s*\((.*?)\)",
                      text, re.DOTALL | re.IGNORECASE)
    if not match:
        return f"rules {label}: unknown (no {context} block — run adopt.py)"
    detail = " ".join(match.group(3).split())
    return f"rules {label}: {match.group(1)} of {match.group(2)} in {document} ({detail}) — as of the last adopt.py run"


def rules_number(root, checks, platform):
    """(lines for the context, review-only titles) from verify_rules.py, or a plain sentence when it cannot run."""
    verifier = os.path.join(checks, "verify_rules.py")
    label = number_labels(checks)[0]
    table = layout_of(root)
    if not os.path.isfile(verifier):
        return [rules_number_from_claude_md(root, checks, table)], []
    battery = os.path.join(checks, "battery.json")
    args = [sys.executable, verifier, "--root", os.path.dirname(os.path.dirname(checks)), "--json"]
    if os.path.isfile(battery):
        args += ["--battery", battery]
    if os.path.isfile(project_config_file(root)):
        args += ["--config", project_config_file(root)]
    document = os.path.join(root, table["rules_document"])
    scope = f"this project's {table['rules_document']}"
    if os.path.isfile(document) and platform:
        args += ["--document", document, "--platform", platform]
    else:
        scope = f"the whole rules corpus (this project has no {table['rules_document']} yet)"
    result = run(args, cwd=root)
    try:
        report = json.loads(result.stdout)
        totals = report["totals"]
    except (ValueError, KeyError, TypeError):
        first = (result.stderr or result.stdout).strip().splitlines()
        return [f"rules {label}: unavailable ({first[0] if first else 'verify_rules.py printed nothing'})"], []
    if not totals.get("total"):
        return [f"rules {label}: unavailable (no rule document was found to count)"], []
    review = [rule["title"] for doc in report["documents"] for rule in doc["rules"] if rule["category"] == "review"]
    off = f" ({totals['off']} switched off in the config)" if totals.get("off") else ""
    line = (f"rules {label}: {totals['machine']} of {totals['total']}{off} ({scope}) · partly {totals['partly']} "
            f"· advisory {totals['advisory']} · reviewer-judged {totals['review']} · process {totals['process']} "
            f"· open {totals['open']}")
    return [line], review


def ratchet_line(root):
    table = layout_of(root)
    baseline_file = table.state_file("ratchet-baseline.json") if table else os.path.join(STATE_DIR, "ratchet-baseline.json")
    try:
        with open(os.path.join(root, baseline_file), encoding="utf-8") as handle:
            baselines = json.load(handle).get("baselines", [])
    except (OSError, ValueError):
        return f"ratchet baselines: none ({baseline_file} is absent) — every ratchet signature counts from 0"
    if not baselines:
        return "ratchet baselines: none listed — every ratchet signature counts from 0"
    parts = [f"{b.get('id')} {b.get('count')} (deadline {b.get('deadline')})" for b in baselines]
    return "ratchet baselines (the count may only fall; past the deadline the check blocks): " + "; ".join(parts)


def self_update_lines(root, checks):
    """What self_update.py (beside the checks) did before the rules are read: the project moves to
    the newest release first, so the rules printed below are the new ones. [] when it is not there."""
    if not checks or not os.path.isfile(os.path.join(checks, "self_update.py")):
        return []
    if checks not in sys.path:
        sys.path.insert(0, checks)
    try:
        import self_update  # noqa: E402  (beside the checks; the one updater)
    except ImportError:
        return []
    return self_update.update(root)


def rule_inputs(root):
    """Name the two daily inputs and surface an incomplete checkout before reporting counts."""
    layout = layout_of(root)
    if not layout:
        return []
    priority, platform = layout.priority_document, layout["rules_document"]
    expected = {priority, platform}
    try:
        with open(os.path.join(root, layout.state_file("installed.json")), encoding="utf-8") as handle:
            manifest = json.load(handle)
        expected.update(path for path in manifest["files"]
                        if path.startswith(layout.rules_dir + "/") and re.search(r"/\d\d-.*\.md$", path))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ["Coast Engineering Standards: cannot check the installed rule files. Re-run adopt.py to restore the manifest."]
    missing = sorted(path for path in expected if not os.path.isfile(os.path.join(root, path)))
    if missing:
        return ["Coast Engineering Standards: missing rule files: " + ", ".join(missing) + ". Restore them with adopt.py before relying on the checks."]
    return [f"Read {priority} and {platform} for every task. Use the task index in {layout['context_file']} "
            "to find all relevant numbered files."]


def rules_at_start(event):
    root = repo_root(event) or event.get("cwd") or os.getcwd()
    updated = self_update_lines(root, checks_dir(root))
    checks = checks_dir(root)
    platform, project_type = platform_of(root)
    lines = updated + ["Coast Engineering Standards — what this session is held to:"]
    if platform:
        lines.append(f"platform: {platform}" + (f" · project type {project_type}" if project_type else "")
                     + f" (from {platform_file(root)})")
    else:
        lines.append(f"platform: unknown — {platform_file(root)} is missing and {ENV_PREFIX}PLATFORM is unset; the scanner hooks "
                     "cannot run until one names the platform")
    if checks:
        lines += rule_inputs(root)
        number, review = rules_number(root, checks, platform)
        lines += number
        if review:
            lines.append(f"review-only rules ({len(review)}, a reviewer judges these — no machine holds them): "
                         + "; ".join(review))
    else:
        lines.append(f"rules {number_labels(checks)[0]}: unknown (no check_rules.py beside this hook or in the checks dir the layout names)")
    lines.append(ratchet_line(root))
    lines.append("session hooks that will refuse: edits to governing files, chained cd, infrastructure commands, "
                 "--no-verify, force pushes, a red scan at commit, ending a turn with unpushed commits, ending a turn "
                 "while format, lint, types or the related tests fail on what the agent changed, a second whole test "
                 "run or whole type check on commits that already had one, and a deploy the builder's own message "
                 "did not ask for.")
    table = config_of(root)
    off = ((table or {}).get("session_hooks") or {}).get("off") or []
    if off:
        lines.append("session hooks switched off in the config (a person's decision, recorded there): " + ", ".join(off))
    lines += red_main_line(root, checks)
    print("\n".join(lines))
    return PASS


def red_main_line(root, checks):
    """One line when the run records say the default branch is red; nothing when it is green,
    has no record, or the records cannot be read within a few seconds."""
    nightly = os.path.join(checks, "nightly.py") if checks else ""
    if not nightly or not os.path.isfile(nightly):
        return []
    try:
        done = subprocess.run([sys.executable, nightly, "red"], cwd=root, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return []
    line = done.stdout.strip()
    return [line] if done.returncode == 0 and line else []


HOOKS = {
    "governing-edit": governing_edit,
    "chained-cd": chained_cd,
    "infra-command": infra_command,
    "no-verify": no_verify,
    "force-push": force_push,
    "scan-at-commit": scan_at_commit,
    "scan-on-edit": scan_on_edit,
    "unpushed-at-stop": unpushed_at_stop,
    "rules-at-start": rules_at_start,
    "own-checks-at-stop": own_checks_at_stop,
    "full-run-once": full_run_once,
    "deploy-needs-ask": deploy_needs_ask,
}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1 or argv[0] not in HOOKS:
        sys.stderr.write("usage: claude-hook.py <hook-id>   one of: " + ", ".join(HOOKS) + "\n")
        return 1
    event = read_event()
    if hook_is_off(argv[0], repo_root(event)):
        sys.stderr.write(f"{argv[0]}: OFF in the project's config (session_hooks.off) — nothing was checked.\n")
        return PASS
    return HOOKS[argv[0]](event)


if __name__ == "__main__":
    sys.exit(main())
