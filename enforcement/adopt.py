#!/usr/bin/env python3
"""adopt.py — install the enforcement layer into a project, idempotently
(enforcement task E2.2; design enforcement/README.md §4.6).

Run from anywhere::

    python3 enforcement/adopt.py <project-dir> [--platform <p>] [--dry-run]
                                 [--by <name>] [--today YYYY-MM-DD]
                                 [--secret-scan] [--jscpd-bin <path>]
                                 [--measure-tools [build,format,lint,tests]]
                                 [--checks-dir <path>] [--init | --yes]
                                 [--owner <name>] [--product <name>] [--org <name>]

What it installs, and who owns each file afterwards:

Every path named below is the layout table's default (``enforcement/checks/
layout.json``, task E5.1) — the one home of the layer's paths. A project's
config overrides a key under ``layout`` (``--checks-dir`` writes one), and
``<state dir>/layout.sh`` is the table rendered for the ``sh`` hooks.

The config (task E5.3): ``<state dir>/config.json``, GOVERNING, written on the
first adoption from ``checks/config.default.json`` — after the on/off
questions, asked once (``--init`` asks again; ``--yes`` takes every default;
a run with no terminal takes the defaults without asking) — and read by every
check from then on. ``--owner``, ``--product`` and ``--org`` fill its ``owner``
keys, which is where every sentence that names a person or a product reads
them from (task E5.5). A later run never rewrites the switches: the file is
the builder's decision, recorded.

* GOVERNED (replaced on every run, never the builder's to edit):
  the checks dir (``.coast-eng-standards/checks/``) — the scanner and its modules and tables
  (``check_rules.py``, ``literals.py``, ``import_matrix.py``, …,
  ``rules_signatures.json``, ``paths.json``, and ``check_doc_comments.py``
  once E1.5 ships it); ``.githooks/pre-commit``, ``pre-push``,
  ``commit-msg``; ``.coast-eng-standards/platform`` (one word); ``.coast-eng-standards/standards-version``
  (the standards commit adopted); ``.coast-eng-standards/seeds.json`` (the checksums below).
* SEEDS (builder-owned): the platform's linter configs from
  ``enforcement/lint/`` and ``docs/domain-rules.md`` from the platform's
  rules document. A seed is written when absent. A linter seed that still
  equals a shipped seed (this version's or the one recorded at install) is
  replaced by the current shipped one; a seed the builder edited is left
  alone with a printed note. A new platform release stamp updates
  ``docs/domain-rules.md`` and preserves local edits in a backup.
* ``--codex`` adds the managed project section of AGENTS.md. Later runs
  refresh an existing section without touching surrounding instructions.
* ``CLAUDE.md``: the block between the ``coast-standards: begin/end``
  markers (the older ``up-coast-standards`` markers are recognised too, so
  a re-adopt replaces that block instead of adding a second) is rewritten
  from ``enforcement/TEMPLATE-PROJECT-CLAUDE.md`` with the platform, the
  standards commit and the enforced/total number (``verify_rules.py`` on
  the project's rules document); text outside the markers is the builder's
  and untouched. A CLAUDE.md with no markers gets the block appended once;
  markers in any other arrangement refuse the run before anything is written.
* ``.coast-eng-standards/installed.json``: the governed files this run put under
  the checks, numbered rules and hook directories; a later run
  removes any of them a newer release stops shipping.
* Baselines (decision 2: written once, the count may only fall, the
  deadline 90 days from the day it was written and never moved here):
  ``.coast-eng-standards/ratchet-baseline.json`` from the scanner's current tree counts
  (``check_rules.py --tree``) and, with ``--measure-tools``, from the tools
  the pre-push battery runs (``.githooks/pre-push --measure build,format,lint,tests``:
  the build's distinct warnings as ``build-warnings``, the formatter's
  findings as ``format-findings``, the linter's as ``lint-findings``, and
  ``tests-missing`` 1 for a project with no test target at all — the rule is "zero NEW warnings", so a
  repository that already carries some ratchets them down instead of being
  refused wholesale; a count of zero writes nothing and the seat stays
  strict). Duplicated code has no baseline: adopt.py reports how many clones
  the tree has outside tests, and the push refuses every one. On a re-run a
  count that fell is lowered (dates kept); a count that rose is left as it
  is and reported — nothing here raises a baseline. ``--lower-baselines``
  writes ONLY the ratchet baseline from the tree as it stands (the project's own
  installed checks measure it) and installs nothing: it is the answer to a
  push refused for a count that fell, and an agent may run it, because a
  baseline can only tighten under it — the deadline and every other governing
  file stay a person's.
* The Claude Code session layer (E2.1, E2.8): ``.coast-eng-standards/hooks/claude-hook.py``
  (GOVERNED) and ``.claude/settings.json`` — its ``hooks`` and
  ``disableAllHooks`` keys are governed and rewritten from
  ``enforcement/hooks/claude-settings.json``, the shipped ``permissions.deny``
  rules are merged in front of the project's own; any other key in an
  existing settings file is the builder's and kept.
* ``git config core.hooksPath .githooks``.
* A first-push secret scan (the first adoption, or ``--secret-scan``): the
  scanner's ``secret-literal`` group over every tracked file; findings are
  printed as FAIL lines and the exit code is 1.

Running it twice on the same tree produces no change the second time; the
report says ``wrote``, ``replaced``, ``unchanged`` or ``kept (builder-edited)``
per file. ``--dry-run`` prints the same report and writes nothing. Stdlib
only. No network, except ``--release``: it fetches a published release of the
standards (a GitHub tag's tarball) into a cache and installs from that copy, so
no clone of the standards repository is needed and "upgrade this project to
1.2.0" is one command. ``.coast-eng-standards/standards-version`` records the release
installed (``1.2.0``), or ``1.2.0+<commit>`` from an unreleased clone.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
STANDARDS_ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(STANDARDS_ROOT, "tools"))
import build_rules as release_stamps  # noqa: E402  (the one reader of the rules' release stamps)
CHECKS_DIR = os.path.join(HERE, "checks")
HOOKS_DIR = os.path.join(HERE, "hooks")
LINT_DIR = os.path.join(HERE, "lint")
TEMPLATE = os.path.join(HERE, "TEMPLATE-PROJECT-CLAUDE.md")
AGENTS_TEMPLATE = os.path.join(HERE, "TEMPLATE-PROJECT-AGENTS.md")
AGENTS_FILE = "AGENTS.md"
BATTERY = os.path.join(CHECKS_DIR, "battery.json")

VERSION_FILE = os.path.join(STANDARDS_ROOT, "CHECKS-VERSION")
LICENSE_FILE = os.path.join(STANDARDS_ROOT, "LICENSE.md")
sys.path.insert(0, CHECKS_DIR)
import layout as layout_table  # noqa: E402 — the one table of the paths the layer names (E5.1)
import config as config_table  # noqa: E402 — the one loader of a project's config (E5.3)
import releases  # noqa: E402 — the one reader of the published versions (newest, fetch, changelog)
import legacy_state  # noqa: E402
CACHE_DIR = releases.CACHE_DIR

HOOK_NAMES = ("pre-commit", "pre-push", "commit-msg")
# The one line a sh hook carries before it has the table: the state dir it finds layout.sh in,
# the environment's <prefix>STATE_DIR first. Rendered at install when the layout differs.
def hook_bootstrap(table):
    return f"${{{table.env('STATE_DIR')}:-{table['state_dir']}}}"
CHECKS_NOT_SHIPPED = {"verify_rules.py", "battery.json", "verify-baseline.json"}  # they read this repo, not a project
# The folders of the layout before 1.1.0. A project adopted then may carry no manifest (installed.json
# came later), so a shipped file's twin found there is the installer's and is moved out on a re-adopt.
LEGACY_FOLDERS = ("Scripts/checks/", "Scripts/hooks/")


def number_label():
    """The headline number's wording, from checks/vocabulary.json (the one place it is defined)."""
    try:
        with open(os.path.join(CHECKS_DIR, "vocabulary.json"), encoding="utf-8") as handle:
            return json.load(handle)["number"]["label"]
    except (OSError, ValueError, KeyError):
        return "enforced by a check"
PLATFORMS = ("ios", "macos", "android", "react-native", "web", "python")
# The session hook ids a config can switch off, with the one sentence each question shows (E5.6).
SESSION_HOOKS = (
    ("governing-edit", "refuse an agent's edit to a file that defines the checks"),
    ("chained-cd", "refuse a `cd X && …` chain (one command with absolute paths instead)"),
    ("infra-command", "refuse infrastructure commands except their read-only forms"),
    ("no-verify", "refuse --no-verify and every other way round the hooks"),
    ("force-push", "refuse a force push"),
    ("scan-at-commit", "scan the staged diff before an agent's commit"),
    ("scan-on-edit", "scan a file after an agent edits it"),
    ("unpushed-at-stop", "refuse to end a turn with commits that are not merged into the default branch and pushed"),
    ("own-checks-at-stop", "refuse to end a turn while format, lint, types or the related tests fail on what the agent changed"),
    ("full-run-once", "refuse a second whole test run or whole type check on commits that already had one"),
    ("deploy-needs-ask", "refuse a deploy command the builder's own message did not ask for, except a listed test deploy"),
    ("rules-at-start", "update to the newest release (auto_update), then print the rules and the number"),
)
# The writing guides: Claude Code skills an agent follows when it writes documentation. They are
# guidance, not checks (nothing can judge prose deterministically), so they are installed as seeds
# the builder may edit, and a project with its own documentation instructions switches them off.
WRITING_GUIDES = (
    ("write-developer-documentation", "how to write READMEs, settings references, troubleshooting pages and release notes"),
    ("write-a-guide", "how to write a short guide to a tool, dashboard or process"),
)
SKILLS_SOURCE = os.path.join(STANDARDS_ROOT, "skills")
SEATS = (
    ("build", "build with warnings as errors"), ("tests", "the platform's test runner"),
    ("lint", "the platform's linter with the shipped config"), ("format", "the formatter in check mode"),
    ("rules-scan", "the rules scanner on what is pushed and on the tree"),
    ("doc-comments", "the whole-tree doc-comment count (advisory)"),
    ("jscpd", "no duplicated code"),
    ("own-checks", "format, lint, types and the related tests on what the push changed, unless already proven"),
    ("gh-ruleset", "the default branch is protected"),
)
JSCPD_PIN = "5.1.2"
JSCPD_MIN_TOKENS = "50"
# The jscpd ignore list (code only: DRY-5 is about duplicated code, and a plan, a transcript or a
# data file repeats itself on purpose) is the layout table's `jscpd_ignore`; pre-push reads the
# same list from the rendered layout.sh.
BLOCK_BEGIN = "<!-- coast-standards: begin"
BLOCK_END = "<!-- coast-standards: end -->"
# The markers before the rename; a re-adopt replaces a block written under them.
OLD_BLOCK_BEGIN = "<!-- up-coast-standards: begin"
OLD_BLOCK_END = "<!-- up-coast-standards: end -->"
SECRET_IDS = {"secret-literal", "secret-file"}

# Where each shipped lint seed lands in a project (the file names the linters read).
LINT_DESTINATIONS = {
    "swiftlint.yml": ".swiftlint.yml",
    "swift-format.json": ".swift-format",
    "detekt.yml": "detekt.yml",
    "lint.xml": "lint.xml",
    ".editorconfig": ".editorconfig",
    "eslint.config.mjs": "eslint.config.mjs",
    "tsconfig.seed.json": "tsconfig.json",
    ".prettierrc.json": ".prettierrc.json",
    "ruff.toml": "ruff.toml",
    "mypy.ini": "mypy.ini",
}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


def git(cwd, *args, check=True):
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if check and done.returncode != 0:
        raise SystemExit(f"adopt.py: git {' '.join(args)} failed in {cwd}: {done.stderr.strip()}")
    return done.stdout.strip()


def clean_git_env():
    """A hook or a worktree exports GIT_DIR and friends; every git call here must see the project only."""
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY", "GIT_PREFIX"):
        os.environ.pop(name, None)


def pbxproj_platforms(project):
    """The Apple platforms an Xcode project builds for, read from every ``*.xcodeproj/project.pbxproj``
    in the project root or one folder down: ``SDKROOT = iphoneos`` / ``macosx`` and the
    ``SUPPORTED_PLATFORMS`` build settings. A set drawn from {"ios", "macos"}."""
    found = set()
    candidates = []
    for name in sorted(os.listdir(project)):
        full = os.path.join(project, name)
        if not os.path.isdir(full) or name.startswith("."):
            continue
        if name.endswith(".xcodeproj"):
            candidates.append(os.path.join(full, "project.pbxproj"))
        else:
            for inner in sorted(os.listdir(full)):
                if inner.endswith(".xcodeproj"):
                    candidates.append(os.path.join(full, inner, "project.pbxproj"))
    for pbxproj in candidates:
        if not os.path.isfile(pbxproj):
            continue
        text = read_bytes(pbxproj).decode("utf-8", "replace")
        for match in re.finditer(r'(?m)^\s*(SDKROOT|SUPPORTED_PLATFORMS)\s*=\s*"?([^";]*)"?\s*;', text):
            words = match.group(2).lower().split()
            if any(w.startswith("iphone") for w in words):
                found.add("ios")
            if "macosx" in words:
                found.add("macos")
    return found


def detect_platform(project):
    """One word from the project's own manifest files, or None when it is not obvious."""
    def has(*names):
        return any(os.path.exists(os.path.join(project, n)) for n in names)
    if has("Package.swift") or any(n.endswith((".xcodeproj", ".xcworkspace")) for n in os.listdir(project)):
        text = ""
        if has("Package.swift"):
            text = read_bytes(os.path.join(project, "Package.swift")).decode("utf-8", "replace")
        ios = ".iOS(" in text
        mac = ".macOS(" in text
        if ios and not mac:
            return "ios"
        if mac and not ios:
            return "macos"
        # An app without Package.swift (or one naming both platforms) is an Xcode project: its
        # pbxproj says which SDK it builds for. Every one of the builder's apps is shaped this way.
        platforms = pbxproj_platforms(project)
        if platforms == {"ios"}:
            return "ios"
        if platforms == {"macos"}:
            return "macos"
        return None
    if has("build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts"):
        return "android"
    if has("package.json"):
        try:
            data = json.loads(read_bytes(os.path.join(project, "package.json")))
        except ValueError:
            data = {}
        deps = {**data.get("dependencies", {}), **data.get("devDependencies", {})}
        return "react-native" if "react-native" in deps else "web"
    if has("pyproject.toml", "requirements.txt", "setup.py", "setup.cfg"):
        return "python"
    return None


def checks_version():
    """The number in CHECKS-VERSION, the one place the standards are versioned."""
    try:
        return read_bytes(VERSION_FILE).decode("utf-8").strip()
    except OSError:
        return "0.0.0"


def standards_version():
    """The release this copy of the standards is: ``1.2.0`` when the copy is a release
    (a tarball, or a clone checked out at the tag ``v1.2.0``), ``1.2.0+<commit>`` from
    a clone that is not at a release tag."""
    version = checks_version()
    if not os.path.exists(os.path.join(STANDARDS_ROOT, ".git")):
        return version
    tagged = subprocess.run(["git", "tag", "--points-at", "HEAD"], cwd=STANDARDS_ROOT, capture_output=True, text=True)
    if tagged.returncode == 0 and f"v{version}" in tagged.stdout.split():
        return version
    done = subprocess.run(["git", "rev-parse", "--short=12", "HEAD"], cwd=STANDARDS_ROOT, capture_output=True, text=True)
    commit = done.stdout.strip() if done.returncode == 0 else ""
    return f"{version}+{commit}" if commit else version


class Adoption:
    def __init__(self, project, platform, dry_run, by, today, jscpd_bin, secret_scan, measure_tools=None, layout=None,
                 config=None):
        self.project = project
        self.platform = platform
        self.layout = layout or layout_table.load(project)
        self.config = config or config_table.load(project)
        self.dry_run = dry_run
        self.by = by
        self.today = today
        self.jscpd_bin = jscpd_bin
        self.secret_scan = secret_scan
        self.measure_tools = measure_tools
        self.lines = []
        self.changed = 0
        self.written = {}  # expected content of each file this installer writes, None for removals
        self.first_adoption = not os.path.isfile(self.path(self.state("platform")))
        if self.measure_tools is None:
            # A first adoption always measures. An existing repository has warnings, lint
            # findings and formatter findings already; without their baselines its first
            # push meets a strict toolchain and refuses everything, which is not a choice
            # anyone should have to make — it is just what adopting an existing repo means.
            self.measure_tools = "build,format,lint,tests" if self.first_adoption else ""
        self.seeds = self.load_json(self.state("seeds.json")) or {}
        self.migrated = False
        self.codex = False
        self.installed = []   # the governed files this run put under the governed folders
        self.standards_commit = self.standards_version()
        self.rules_document = None   # the document the number is counted from, once install_seeds decides

    # -- small helpers

    def path(self, relative):
        return os.path.join(self.project, relative)

    def state(self, name):
        """A file in the state dir, by the layout's name for it."""
        return self.layout.state_file(name)

    @property
    def governed_folders(self):
        """The folders whose every file is the installer's: what a release stops shipping is removed
        from them on the next run (the state dir's installed.json records what this one put there)."""
        return (self.layout["checks_dir"] + "/", self.layout["hooks_dir"] + "/", self.layout.session_hook_dir + "/",
                self.layout.rules_dir + "/")

    def load_json(self, relative):
        full = self.path(relative)
        if not os.path.isfile(full):
            return None
        try:
            return json.loads(read_bytes(full))
        except ValueError:
            return None

    def say(self, verb, relative, note=""):
        if verb == "removed":
            self.written[relative] = None
        self.lines.append(f"{verb:<22} {relative}{(' — ' + note) if note else ''}")
        if verb.startswith(("wrote", "replaced", "removed", "would")):
            self.changed += 1

    def standards_version(self):
        return standards_version()

    def put(self, relative, data: bytes, executable=False, governed=True):
        """Write a governed file when its content differs; report what happened."""
        full = self.path(relative)
        if governed and relative.startswith(self.governed_folders):
            self.installed.append(relative)
        exists = os.path.isfile(full)
        same = exists and read_bytes(full) == data and (not executable or os.access(full, os.X_OK))
        if same:
            self.say("unchanged", relative)
            return False
        verb = ("would replace" if exists else "would write") if self.dry_run else ("replaced" if exists else "wrote")
        self.say(verb, relative, "governed" if governed else "")
        if not self.dry_run:
            self.written[relative] = sha256(data)
            os.makedirs(os.path.dirname(full) or ".", exist_ok=True)
            with open(full, "wb") as handle:
                handle.write(data)
            if executable:
                os.chmod(full, os.stat(full).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        return True

    def put_json(self, relative, data):
        return self.put(relative, (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))

    def put_seed(self, relative, data: bytes, replace_when_unedited=True):
        """A builder-owned seed: written when absent, replaced only while it still equals a shipped seed."""
        full = self.path(relative)
        shipped = sha256(data)
        recorded = self.seeds.get(relative, {}).get("sha256")
        if not os.path.isfile(full):
            self.say("would write" if self.dry_run else "wrote", relative, "seed — yours to edit from here")
            if not self.dry_run:
                self.written[relative] = shipped
                os.makedirs(os.path.dirname(full) or ".", exist_ok=True)
                with open(full, "wb") as handle:
                    handle.write(data)
            self.seeds[relative] = {"sha256": shipped, "written": self.today.isoformat()}
            return
        current = sha256(read_bytes(full))
        if current == shipped:
            self.say("unchanged", relative, "seed")
            self.seeds[relative] = {"sha256": shipped, "written": self.seeds.get(relative, {}).get("written", self.today.isoformat())}
            return
        if replace_when_unedited and current == recorded:
            self.say("would replace" if self.dry_run else "replaced", relative, "seed still matched the shipped one, so it took this version")
            if not self.dry_run:
                self.written[relative] = shipped
                with open(full, "wb") as handle:
                    handle.write(data)
            self.seeds[relative] = {"sha256": shipped, "written": self.today.isoformat()}
            return
        self.say("kept (builder-edited)", relative, "differs from the shipped seed; not touched")

    # -- the steps

    def note_case_folded_collision(self):
        """macOS folds case: writing Scripts/ beside an existing scripts/ lands the checks inside scripts/,
        git records them there, and a Linux clone — where the two spellings are different folders —
        finds nothing at the path the hooks and settings name. Said out loud, with the way out:
        ``--checks-dir`` puts the checks inside the folder the project already has (E5.1)."""
        checks = self.layout["checks_dir"]
        wanted = checks.split("/")[0]
        for name in os.listdir(self.project):
            if name != wanted and name.lower() == wanted.lower() and os.path.isdir(self.path(name)):
                self.say("note", f"{wanted}/", f"this project already has {name}/ — on this case-folding filesystem the "
                         f"checks land inside it and git records them as {name}/{checks[len(wanted) + 1:]}; a Linux clone "
                         f"will not find them at {checks}. Adopt with --checks-dir {name}/{checks[len(wanted) + 1:]} "
                         f"(or rename {name}/) if the project is built anywhere but a Mac")

    def install_checks(self):
        self.note_case_folded_collision()
        for name in sorted(os.listdir(CHECKS_DIR)):
            source = os.path.join(CHECKS_DIR, name)
            if not os.path.isfile(source) or name in CHECKS_NOT_SHIPPED or name.startswith("."):
                continue
            if not name.endswith((".py", ".json")):
                continue
            self.put(f"{self.layout['checks_dir']}/{name}", read_bytes(source), executable=name.endswith(".py"))

    def render_hook(self, data: bytes) -> bytes:
        """A shipped sh hook carries one name of its own — the state dir it sources layout.sh from,
        written as the table's default; a project whose layout differs gets it rendered."""
        shipped, own = hook_bootstrap(layout_table.defaults()), hook_bootstrap(self.layout)
        return data if shipped == own else data.replace(shipped.encode("utf-8"), own.encode("utf-8"))

    def install_config(self):
        """The config: written once from the defaults (the answers, the builder flags and the layout
        overrides folded in), then left alone — a later run only writes the keys a flag names.
        The switches are the builder's, recorded in a GOVERNING file. Then the layout rendered for the
        sh hooks, which carries the config's switches too."""
        self.config["layout"] = self.layout.overrides()
        data = config_table.dump(self.config).encode("utf-8")
        relative = self.state(config_table.FILE_NAME)
        exists = os.path.isfile(self.path(relative))
        self.put(relative, data)
        if not exists:
            self.say("note", relative, "the project's switches and names — a person's file to edit; an agent cannot")
        self.put(self.state(layout_table.SCRIPT_FILE), self.layout.to_sh().encode("utf-8"))

    def install_hooks(self):
        hooks = self.layout["hooks_dir"]
        for name in HOOK_NAMES:
            source = os.path.join(HOOKS_DIR, name)
            if not os.path.isfile(source):
                self.say("note", f"{hooks}/{name}", "not shipped by the standards repo yet")
                continue
            self.put(f"{hooks}/{name}", self.render_hook(read_bytes(source)), executable=True)
        self.install_config()
        if (self.config.get("fixer") or {}).get("command"):
            self.say("note", self.state(config_table.FILE_NAME),
                     "fixer.command is configured. Automated fixes can use a model account. Review before scheduling.")
        self.put(self.state("platform"), (self.platform + "\n").encode("utf-8"))
        self.put(self.state("standards-version"), (self.standards_commit + "\n").encode("utf-8"))
        self.install_claude_hooks()

    def install_claude_hooks(self):
        """The Claude Code session layer (E2.1, decision 3): the one hook entry point, governed,
        and the committed .claude/settings.json — its ``hooks`` key is governed and rewritten from
        the shipped template; every other key in an existing settings file is the builder's and kept."""
        entry = os.path.join(HOOKS_DIR, "claude-hook.py")
        template = os.path.join(HOOKS_DIR, "claude-settings.json")
        settings = self.layout["settings_file"]
        if not os.path.isfile(entry) or not os.path.isfile(template):
            self.say("note", settings, "the Claude Code hooks are not shipped by the standards repo yet")
            return
        self.put(self.layout["session_hook"], read_bytes(entry), executable=True)
        # rendered, not copied: every path in the template is a {key} of the layout table
        with open(template, encoding="utf-8") as handle:
            shipped = json.loads(self.layout.expand(handle.read()))
        existing = self.load_json(settings) or {}
        merged = dict(existing)
        merged["hooks"] = shipped["hooks"]
        merged["_comment"] = shipped.get("_comment", "")
        # E2.8: the permission layer travels with the hooks. `disableAllHooks` is replaced (a project false
        # overrides a user true, per the hooks page); the shipped deny rules go in front of the project's own
        # deny list, once each; the project's allow/ask and every other key are the builder's and kept.
        if "disableAllHooks" in shipped:
            merged["disableAllHooks"] = shipped["disableAllHooks"]
        shipped_deny = list((shipped.get("permissions") or {}).get("deny") or [])
        if shipped_deny:
            permissions = dict(existing.get("permissions") or {})
            own = [rule for rule in (permissions.get("deny") or []) if rule not in shipped_deny]
            if self.migrated:
                own = [rule for rule in own if rule not in legacy_state.OLD_DENIES]
            permissions["deny"] = shipped_deny + own
            merged["permissions"] = permissions
        self.put_json(settings, merged)

    def remove_stale_governed(self):
        """A module renamed or dropped upstream leaves its old file in the checks dir (or a hook in
        the hooks dir) for ever, and a stale module still imports. The manifest says what the last run
        installed; whatever it named that this run did not put back is removed — a file a release
        stopped shipping, or one the layout moved (a project adopted before 1.1.0 carried the checks
        under a Scripts/ folder; the manifest names them, so the move leaves nothing behind). Only
        files the installer itself wrote are ever touched, and a folder emptied by that is removed."""
        previous = self.load_json(self.state("installed.json")) or {}
        listed = set(previous.get("files", []))
        shipped_names = {os.path.basename(relative) for relative in self.installed if not relative.startswith(self.layout.rules_dir + "/")}
        for folder in LEGACY_FOLDERS:
            if os.path.isdir(self.path(folder)):
                listed.update(folder + name for name in os.listdir(self.path(folder)) if name in shipped_names)
        emptied = set()
        for relative in sorted(listed):
            if relative in self.installed:
                continue
            full = self.path(relative)
            if not os.path.isfile(full):
                continue
            self.say("would remove" if self.dry_run else "removed", relative,
                     "this release no longer ships it" if relative.startswith(self.governed_folders) else "the layout moved it")
            if not self.dry_run:
                os.remove(full)
                emptied.add(os.path.dirname(full))
        for folder in sorted(emptied, key=len, reverse=True):
            while folder and folder != self.project and os.path.isdir(folder) and not os.listdir(folder):
                os.rmdir(folder)
                folder = os.path.dirname(folder)
        self.put_json(self.state("installed.json"), {
            "_comment": "The governed files adopt.py installed; a later run removes any of them a newer release stops shipping.",
            "files": sorted(set(self.installed))})

    def install_seeds(self):
        battery = json.loads(read_bytes(BATTERY))
        linters = battery.get("platforms", {}).get(self.platform, {}).get("linters", {})
        for linter, entry in linters.items():
            if config_table.is_off(self.config, "linters", linter):
                self.say("note", linter, "OFF in the config (linters.off) — no config seeded, the seat skips it")
                continue
            config = entry.get("config", "")
            name = os.path.basename(config)
            source = os.path.join(STANDARDS_ROOT, config)
            dest = LINT_DESTINATIONS.get(name, name)
            if not os.path.isfile(source):
                self.say("note", dest, f"the {linter} config {config} is not shipped by the standards repo yet")
                continue
            # rendered, not copied: a seed names the layer's own folder as a {key} of the
            # layout table, so the project's linter never lints the checks (E5.1's shape).
            self.put_seed(dest, self.layout.expand(read_bytes(source).decode("utf-8")).encode("utf-8"))
        rules_doc = os.path.join(STANDARDS_ROOT, "rules", "platform", f"domain-rules-{self.platform}.md")
        if os.path.isfile(rules_doc):
            self.put_rules_document(read_bytes(rules_doc))
        else:
            self.say("note", self.layout["rules_document"], f"no rules document for {self.platform} in the standards repo")

    def put_rules_document(self, shipped):
        """docs/domain-rules.md belongs to the builder, and it is also versioned. Its first line names the
        release in which its text last changed (tools/build_rules.py keeps that stamp; the old
        `coast-rules-version: N` stamps count as older than any release). A copy from an older release is
        replaced, and the copy it replaces is written beside it so nothing the builder wrote is lost. A copy
        whose only difference is the stamp is replaced with no backup. A copy with no stamp is upgraded only
        when it is still the unedited file this installer wrote. A copy at the current release that differs
        is the builder's edit, and is left alone."""
        relative = self.layout["rules_document"]
        full = self.path(relative)
        shipped_path = os.path.join(STANDARDS_ROOT, "rules", "platform", f"domain-rules-{self.platform}.md")
        if not os.path.isfile(full):
            self.put_seed(relative, shipped, replace_when_unedited=False)
            self.rules_document = shipped_path
            return
        current = read_bytes(full)
        if current == shipped:
            self.say("unchanged", relative, "seed")
            return
        current_text, shipped_text = current.decode("utf-8"), shipped.decode("utf-8")
        have_label = release_stamps.stamp_label(current_text)
        want_label = release_stamps.stamp_label(shipped_text)
        unedited_seed = self.seeds.get(relative, {}).get("sha256") == sha256(current)
        older = (release_stamps.release_key(have_label) < release_stamps.release_key(want_label)
                 if have_label is not None else unedited_seed)
        if not older:
            self.say("kept (builder-edited)", relative, "differs from the shipped rules at the same release; not touched")
            return
        if release_stamps.without_stamp(current_text) != release_stamps.without_stamp(shipped_text) and not unedited_seed:
            base, extension = os.path.splitext(relative)
            kept = f"{base}.v{have_label or 'unstamped'}{extension}"
            self.put(kept, current, governed=False)
            note = f"the copy it replaced is {kept}, so anything you wrote in it is still there"
        else:
            note = "only the stamp or unedited text changed, so no backup was kept"
        self.put(relative, shipped, governed=False)
        self.seeds[relative] = {"sha256": sha256(shipped), "written": self.today.isoformat()}
        self.say("note", relative, f"rules from release {have_label or 'unstamped'} → {want_label}; {note}")
        # count from the document that will be there, so a --dry-run reports the real number
        self.rules_document = shipped_path

    def rules_number(self):
        """verify_rules.py on the project's rules document (the corpus document when it has none)."""
        document = self.rules_document or self.path(self.layout["rules_document"])
        if not os.path.isfile(document):
            document = os.path.join(STANDARDS_ROOT, "rules", "platform", f"domain-rules-{self.platform}.md")
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as handle:
            handle.write(config_table.dump(self.config))   # the project's switches, as they will be on disk (a dry run too)
            config_file = handle.name
        try:
            done = subprocess.run([sys.executable, os.path.join(CHECKS_DIR, "verify_rules.py"), "--document", document,
                                   "--platform", self.platform, "--json", "--config", config_file],
                                  cwd=STANDARDS_ROOT, capture_output=True, text=True)
        finally:
            os.remove(config_file)
        try:
            totals = json.loads(done.stdout)["totals"]
        except (ValueError, KeyError):
            totals = {}
        return {key: totals.get(key, 0) for key in ("machine", "partly", "advisory", "review", "process", "off", "open", "total")}

    def block_span(self, text, context=None):
        """Where the standards block sits in an agent context file: (start, end) of the last begin marker and the
        first end marker after it, None when the file has no markers. Both marker names count (a
        block written under the old ``up-coast-standards`` name is replaced, not doubled). Markers
        in any other arrangement — an end before its begin, a begin with no end, a stray marker
        outside the pair — are refused out loud: the old code appended a block on every run and,
        after an orphaned begin, deleted the builder's text on the next. Nothing is guessed here."""
        begins = [m.start() for m in re.finditer(re.escape(BLOCK_BEGIN) + "|" + re.escape(OLD_BLOCK_BEGIN), text)]
        ends = [(m.start(), m.end()) for m in re.finditer(re.escape(BLOCK_END) + "|" + re.escape(OLD_BLOCK_END), text)]
        if not begins and not ends:
            return None
        problem = None
        if len(begins) != 1 or len(ends) != 1:
            problem = f"{len(begins)} begin marker(s) and {len(ends)} end marker(s)"
        elif ends[0][0] < begins[0]:
            problem = "the end marker comes before the begin marker"
        if problem:
            raise SystemExit(f"adopt.py: {context or self.layout['context_file']} has " + problem + " — keep exactly one "
                             f"'{BLOCK_BEGIN} … -->' … '{BLOCK_END}' pair (or none) and run again; nothing was written")
        return begins[-1], ends[0][1]

    def writing_guides_on(self):
        return [name for name, _ in WRITING_GUIDES if not config_table.is_off(self.config, "writing_guides", name)]

    def install_writing_guides(self):
        """Each writing guide that is on goes into the project's skills folder as a seed. One that is
        switched off is removed while it still matches what was installed, and kept (with a note) once edited."""
        on = self.writing_guides_on()
        for name, _ in WRITING_GUIDES:
            relative = f"{self.layout['skills_dir']}/{name}/SKILL.md"
            if name in on:
                source = os.path.join(SKILLS_SOURCE, name, "SKILL.md")
                if not os.path.isfile(source):
                    self.say("note", relative, f"the standards repo does not ship the {name} guide")
                    continue
                self.put_seed(relative, read_bytes(source))
                continue
            full = self.path(relative)
            recorded = self.seeds.get(relative, {}).get("sha256")
            if not os.path.isfile(full):
                self.seeds.pop(relative, None)
                continue
            if recorded and sha256(read_bytes(full)) == recorded:
                self.say("would remove" if self.dry_run else "removed", relative, "OFF in the config (writing_guides.off)")
                if not self.dry_run:
                    os.remove(full)
                    folder = os.path.dirname(full)
                    if not os.listdir(folder):
                        os.rmdir(folder)
                self.seeds.pop(relative, None)
            else:
                self.say("kept (builder-edited)", relative, "OFF in the config, but edited here, so it was not removed")

    @property
    def standards_url(self):
        """Link to the exact release or checkout that supplied the project rules."""
        version, _, commit = self.standards_commit.partition("+")
        return f"https://github.com/{releases.RELEASES_REPO}/blob/{commit or 'v' + version}"

    def install_rule_references(self):
        """Ship the numbered rules with the checks. Only their task cues go in the context file."""
        folder = os.path.join(STANDARDS_ROOT, "rules")
        destination = self.layout.rules_dir
        self.put(f"{destination}/LICENSE.md", read_bytes(LICENSE_FILE))
        cues = []
        for name in sorted(os.listdir(folder)):
            if not re.fullmatch(r"\d\d-.*\.md", name):
                continue
            text = read_bytes(os.path.join(folder, name)).decode("utf-8")
            text = text.replace("](../docs/", f"]({self.standards_url}/docs/")
            text = text.replace("](README.md)", f"]({self.standards_url}/rules/README.md)")
            self.put(f"{destination}/{name}", text.encode("utf-8"))
            if not name.startswith("00-"):
                cue = next((line for line in text.splitlines() if line.startswith("Read this when")), None)
                if not cue:
                    raise SystemExit(f"adopt.py: {name} needs a 'Read this when' line for the task index")
                cues.append(f"- `{name}` {cue.split('. ')[0].rstrip('.')}.")
        return "\n".join(cues)

    def context_reference(self, path):
        """Claude imports are relative to the context file. Give a plain path for names with spaces."""
        base = os.path.dirname(self.layout["context_file"]) or "."
        relative = os.path.relpath(path, base)
        if not re.fullmatch(r"[\w./-]+", relative):
            return f"`{path}` (read this file directly from the project root)"
        return "@" + ("" if relative.startswith("../") else "./") + relative

    def install_agent_contexts(self, task_index):
        counts = self.rules_number()
        owner = self.config.get("owner") or {}
        values = {"STANDARDS_URL": self.standards_url, "PLATFORM": self.platform,
                  "PRIORITY_DOCUMENT": self.layout.priority_document,
                  "PRIORITY_INPUT": self.context_reference(self.layout.priority_document),
                  "PLATFORM_INPUT": self.context_reference(self.layout["rules_document"]),
                  "TASK_INDEX": task_index, "RULES_DIR": self.layout.rules_dir,
                  "STANDARDS_COMMIT": self.standards_commit, "RULES_DOCUMENT": self.layout["rules_document"],
                  "ENFORCED": counts["machine"], "TOTAL": counts["total"], "PARTLY": counts["partly"],
                  "ADVISORY": counts["advisory"], "REVIEW": counts["review"], "PROCESS": counts["process"],
                  "OFF": counts["off"], "OPEN": counts["open"],
                  "SWITCHED_OFF": f" ({counts['off']} switched off in the config)" if counts["off"] else "",
                  "OWNER": owner.get("name") or "the builder", "PRODUCT": owner.get("product") or "this project",
                  "PRODUCT_AT_START": owner.get("product") or "This project",
                  "CHECKS_DIR": self.layout["checks_dir"], "HOOKS_DIR": self.layout["hooks_dir"],
                  "STATE_DIR": self.layout["state_dir"], "SESSION_HOOK": self.layout["session_hook"],
                  "SETTINGS_FILE": self.layout["settings_file"], "CONFIG_FILE": self.state(config_table.FILE_NAME),
                  "EXCEPTIONS_FILE": self.state("rules-exceptions.json"),
                  "WRITING_GUIDES": self.writing_guides_sentence(),
                  "VERSIONING": self.versioning_sentence(),
                  "TODAY": self.today.isoformat(), "UNTIL": (self.today + _dt.timedelta(days=14)).isoformat()}
        self.install_context(self.layout["context_file"], TEMPLATE, values)
        self.say("note", self.layout["context_file"], f"rules {number_label()} {counts['machine']} of {counts['total']}")
        if self.codex:
            self.install_context(AGENTS_FILE, AGENTS_TEMPLATE, values)

    def install_context(self, context, template, values):
        """Replace the managed section and keep all project instructions outside it."""
        filled = read_bytes(template).decode("utf-8")
        block = re.sub(r"\{\{([A-Z_]+)\}\}", lambda match: str(values[match.group(1)]), filled).strip("\n")
        full = self.path(context)
        if os.path.isfile(full):
            existing = read_bytes(full).decode("utf-8")
            span = self.block_span(existing, context)
            if span:
                start, end = span
                new = existing[:start] + block + existing[end:]
            else:
                new = existing + ("\n" if existing.endswith("\n") else "\n\n") + block + "\n"
        else:
            new = f"# {os.path.basename(self.project)} — Agent Context\n\n{block}\n"
        self.put(context, new.encode("utf-8"), governed=False)

    def versioning_sentence(self):
        """What the project's CLAUDE.md tells an agent about how its versions are chosen (rules/07)."""
        versioning = self.config.get("versioning") or {}
        scheme, custom = versioning.get("scheme", "semver"), (versioning.get("custom") or "").strip()
        if scheme == "custom":
            return f"This project's own version scheme, which you follow instead of the default: {custom}"
        if scheme == "calver":
            suffix = f" The builder describes the form: {custom}" if custom else ""
            return f"This project's versions are built from the release date (calendar versioning).{suffix}"
        return ("This project uses semantic versioning as rules/07 describes it: 0.x for beta releases, 1.0 for the first "
                "public launch, a minor version for new functionality, a patch version for bug fixes and very small changes only, "
                "a major version for something significant.")

    def writing_guides_sentence(self):
        on = self.writing_guides_on()
        if not on:
            return "This project uses its own documentation instructions; the standards install no writing guide."
        names = ", ".join(f"`{self.layout['skills_dir']}/{name}/SKILL.md`" for name in on)
        return (f"When you write or change documentation, follow the writing guides in {names}. "
                "They are guidance, not checks: no machine refuses a sentence, and a reviewer reads the result.")

    def bind_theme(self):
        """An existing app already has a theme file, almost never at the platform's default
        path; unbound, it fails `second-theme-file` on every push. Bind the one it has (the
        first, sorted, when there are several — the others are then real second theme files)
        as the project's own `theme` class, and its folder as `ui_lib`, in .coast-eng-standards/paths.json.
        A builder edits it from there (it is GOVERNING: agents never do). A later run leaves it alone
        unless the theme file it names has moved: then only `theme`, and the `ui_lib` this wrote, change."""
        bindings = self.load_json(self.state("paths.json"))
        bound = self.bound_theme(bindings)
        if bindings is not None and (not bound or any("*" in path or os.path.exists(self.path(path)) for path in bound)):
            return
        done = subprocess.run([sys.executable, os.path.join(CHECKS_DIR, "check_rules.py"), "--tree", "--platform", self.platform],
                              cwd=self.project, capture_output=True, text=True, env=clean_git_env())
        found = sorted(set(re.findall(r"^FAIL rules (\S+?):\d+:second-theme-file:", done.stdout, re.M)))
        if not found:
            return
        # The theme is the project's design-token home, not whichever path sorts first
        # (one adopting web project's tokens live in src/styles/, and alphabetical order picked
        # src/lib/email/tokens.ts). Rank by where a token file actually lives, then bind
        # EVERY token file in that folder: tokens.css and tokens.ts beside each other are
        # one token set in two formats, not a second theme.
        found.sort(key=lambda path: (-self.theme_rank(path), path))
        theme = found[0]
        folder = os.path.dirname(theme)
        siblings = [f for f in found if os.path.dirname(f) == folder] if folder else [theme]
        classes = {"theme": siblings}
        if folder:
            classes["ui_lib"] = [folder + "/**"]
        if bound:
            mine = bindings["platforms"][self.platform]["classes"]
            if mine.get("ui_lib") == [os.path.dirname(bound[0]) + "/**"]:
                del mine["ui_lib"]
            mine.update(classes)
        else:
            bindings = {
                "_comment": "This project's own path-class bindings, merged over the platform's defaults (enforcement/README.md section 4.2). Written by adopt.py from the theme file it found; a builder edits it from here, and adopt.py binds the theme again only when that file has moved.",
                "platforms": {self.platform: {"classes": classes}}}
        self.put_json(self.state("paths.json"), bindings)
        self.say("note", self.state("paths.json"), "bound the theme " + ", ".join(siblings)
                 + (f" (the folder {folder}/ is the UI library)" if folder else ""))
        elsewhere = [f for f in found if f not in siblings]
        if elsewhere:
            self.say("note", self.state("paths.json"), "theme-shaped files outside that folder still refuse as second theme files: "
                     + ", ".join(elsewhere))

    def measure_tool_counts(self):
        """The counts the pre-push tools report in --measure mode (the installed hook is the one
        home of the build and format commands): {id: count}. A tool that cannot run is a note."""
        if not self.measure_tools:
            return {}
        hook = self.path(f"{self.layout['hooks_dir']}/pre-push")
        if not os.path.isfile(hook):
            self.say("note", "tool ratchets", "the pre-push hook is not installed, so nothing was measured")
            return {}
        env = dict(os.environ, **{self.layout.env("CHECKS_DIR"): self.path(self.layout["checks_dir"])})
        for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY", "GIT_PREFIX"):
            env.pop(name, None)
        done = subprocess.run(["sh", hook, "--measure", self.measure_tools], cwd=self.project, capture_output=True, text=True, env=env)
        counts = {m.group(1): int(m.group(2)) for m in re.finditer(r"^MEASURE (\S+) (\d+)$", done.stdout, re.M)}
        # The per-file map (E8): a push that rebuilds or lints only what it changed is judged
        # against these files' numbers, so the map travels with the count.
        self.measured_files = {}
        for match in re.finditer(r"^MEASURE-FILE (\S+) (\d+) (.+)$", done.stdout, re.M):
            self.measured_files.setdefault(match.group(1), {})[match.group(3)] = int(match.group(2))
        for signature_id in counts:
            if signature_id in ("build-warnings", "format-findings", "lint-findings"):
                self.measured_files.setdefault(signature_id, {})
        if done.returncode != 0:
            failed = [line for line in (done.stdout + done.stderr).splitlines() if line.startswith(("FAIL ", "gate: ")) and "failed" in line]
            self.say("note", "tool ratchets", "a tool did not finish, so its count was not measured: " + ("; ".join(failed[-2:]) or "see the build output"))
        for signature_id, count in sorted(counts.items()):
            self.say("note", "tool ratchets", f"{signature_id} measured {count}" + ("" if count else " — the seat stays strict"))
        existing = self.load_json(self.state("ratchet-baseline.json")) or {}
        held = {e.get("id") for e in existing.get("baselines", []) if isinstance(e, dict)}
        # a count of zero writes nothing (the seat stays strict) unless an entry exists to lower
        return {k: v for k, v in counts.items() if v > 0 or k in held}

    def bound_theme(self, bindings):
        """The theme files a project's paths.json names for this platform; empty when it names none."""
        try:
            theme = bindings["platforms"][self.platform]["classes"]["theme"]
        except (KeyError, TypeError):
            return []
        return [path for path in theme if isinstance(path, str)] if isinstance(theme, list) else []

    @staticmethod
    def theme_rank(path):
        """How much a path looks like the project's design-token home. Higher wins."""
        lowered = path.lower()
        score = 0
        for weight, marker in enumerate(("/styles/", "/style/", "/theme/", "/themes/", "/designsystem/",
                                         "/design-system/", "/design/", "/tokens/")):
            if marker in lowered:
                score = max(score, 20 - weight)
        name = os.path.basename(lowered)
        if name.startswith(("tokens.", "theme.", "colors.", "palette.")):
            score += 5
        return score

    def lower_baselines(self):
        """Only the ratchet baseline, from the tree as it stands: a count that fell is lowered, one that rose is
        left and reported, and nothing is installed. The project's own installed scanner does the measuring, so the
        number written is the number the next push judges — not a newer standards checkout's."""
        clean_git_env()
        self.write_ratchet_baseline(scanner=self.path(os.path.join(self.layout["checks_dir"], "check_rules.py")))
        self.report_clones()

    def write_ratchet_baseline(self, scanner=None):
        if scanner is None or not os.path.isfile(scanner):
            scanner = os.path.join(CHECKS_DIR, "check_rules.py")
        done = subprocess.run([sys.executable, scanner, "--tree", "--platform", self.platform,
                               "--today", self.today.isoformat()], cwd=self.project, capture_output=True, text=True)
        counts = {}
        for match in re.finditer(r"^(?:OK|FAIL) ratchet (\S+): (\d+) in the tree", done.stdout, re.M):
            counts[match.group(1)] = int(match.group(2))
        counts.update(self.measure_tool_counts())
        existing = self.load_json(self.state("ratchet-baseline.json")) or {}
        entries = {e["id"]: e for e in existing.get("baselines", []) if isinstance(e, dict) and "id" in e}
        deadline = (self.today + _dt.timedelta(days=self.config["ratchet_days"])).isoformat()
        measured_files = getattr(self, "measured_files", {})
        for signature_id, count in sorted(counts.items()):
            entry = entries.get(signature_id)
            files = measured_files.get(signature_id)
            if entry is None:
                entries[signature_id] = entry = {"id": signature_id, "count": count, "deadline": deadline,
                                                 "written": self.today.isoformat(), "by": self.by, "moves": []}
            elif count < entry.get("count", 0):
                self.say("note", self.state("ratchet-baseline.json"), f"{signature_id} fell {entry.get('count')} → {count}; lowered (its deadline {entry.get('deadline')} stays)")
                entry["count"] = count
            elif count > entry.get("count", 0):
                self.say("note", self.state("ratchet-baseline.json"), f"{signature_id} is {count} in the tree, above its baseline of {entry.get('count')} — NOT raised; the push will refuse until it comes down")
                files = None   # the map matches the count it was measured with, so a rise leaves both as they were
            if files is not None:
                entry["files"] = {path: files[path] for path in sorted(files)}
        data = {"_comment": "Ratchet baselines (enforcement/README.md decision 2): each count may only fall; past its deadline the check blocks. "
                            "Only a person moves a deadline, recorded under moves. A tool entry's files map is the count per file, "
                            "written by adopt.py --measure-tools: a push that rebuilds or lints only what it changed is judged against those files' numbers (E8).",
                "baselines": [entries[k] for k in sorted(entries)]}
        self.put_json(self.state("ratchet-baseline.json"), data)

    def find_jscpd(self):
        if self.jscpd_bin:
            return [self.jscpd_bin]
        env = os.environ.get("JSCPD_BIN")
        if env:
            return [env]
        found = shutil.which("jscpd")
        if found:
            return [found]
        if not shutil.which("npx"):
            return None
        probe = subprocess.run(["npx", "--no-install", "jscpd", "--version"], cwd=self.project, capture_output=True, text=True)
        if probe.returncode == 0:
            return ["npx", "--no-install", "jscpd"]
        return None

    def report_clones(self):
        """Duplicated code has no allowance (DRY-5): the push refuses every clone outside tests, so this
        only measures and says how many there are to fix. A clone baseline from an earlier release is
        removed: nothing reads it any more, and keeping it would suggest clones may be carried."""
        relative = self.state("jscpd-baseline.json")
        if os.path.isfile(self.path(relative)):
            self.say("would remove" if self.dry_run else "removed", relative, "duplicated code has no allowance any more")
            if not self.dry_run:
                os.remove(self.path(relative))
        command = self.find_jscpd()
        if command is None:
            self.say("note", "jscpd", f"jscpd is not installed; install jscpd@{JSCPD_PIN} — the pre-push jscpd seat refuses without it")
            return
        globs = subprocess.run([sys.executable, os.path.join(CHECKS_DIR, "check_rules.py"), "--non-code-globs",
                                "--platform", self.platform], cwd=self.project, capture_output=True, text=True).stdout.strip()
        ignore = ",".join(part for part in (self.layout.jscpd_ignore, globs) if part)
        with tempfile.TemporaryDirectory() as scratch:
            done = subprocess.run([*command, ".", "--min-tokens", JSCPD_MIN_TOKENS, "--ignore", ignore,
                                   "--reporters", "json", "--output", scratch, "--silent"],
                                  cwd=self.project, capture_output=True, text=True)
            report = os.path.join(scratch, "jscpd-report.json")
            if not os.path.isfile(report):
                self.say("note", "jscpd", f"jscpd did not produce a report: {done.stderr.strip() or done.stdout.strip()[:200]}")
                return
            clones = json.loads(read_bytes(report))["statistics"]["total"]["clones"]
        if clones:
            self.say("note", "jscpd", f"{clones} duplicated block(s) outside tests — the push to the default branch refuses every one until they are fixed")

    def set_hooks_path(self):
        hooks = self.layout["hooks_dir"]
        current = git(self.project, "config", "--get", "core.hooksPath", check=False)
        if current and self.same_directory(current, hooks):
            # The same directory spelled another way (an absolute path, a trailing slash): a
            # re-adopt must never record our own hooks as the project's previous ones, or the
            # pre-push would run itself after itself.
            current = hooks
        self.forget_previous_hooks_that_are_ours(hooks)
        if current and current != hooks:
            self.keep_existing_hooks(current)
        elif not current:
            # No hooksPath means git runs the hooks in its own hooks directory (pre-commit-framework,
            # lefthook and the old husky install there). Pointing core.hooksPath at our hooks dir
            # would switch them off without a word — §4.8 promises they are not.
            git_hooks = git(self.project, "rev-parse", "--git-path", "hooks", check=False)
            if git_hooks and any(os.access(os.path.join(self.project, git_hooks, name), os.X_OK)
                                 and os.path.isfile(os.path.join(self.project, git_hooks, name)) for name in HOOK_NAMES):
                self.keep_existing_hooks(git_hooks)
        if current == hooks:
            self.say("unchanged", "git config core.hooksPath", hooks)
            return
        self.say("would set" if self.dry_run else "set", "git config core.hooksPath", hooks)
        if not self.dry_run:
            git(self.project, "config", "core.hooksPath", hooks)

    def same_directory(self, a, b):
        """Whether two hook paths, relative to the project or absolute, name one directory."""
        return os.path.realpath(os.path.join(self.project, a)) == os.path.realpath(os.path.join(self.project, b))

    def forget_previous_hooks_that_are_ours(self, hooks):
        """An earlier adopt that recorded our own hooks directory as the project's previous
        hooks left a pre-push that would call itself; the record is removed."""
        recorded = os.path.join(self.project, self.state("previous-hooks-path"))
        if not os.path.isfile(recorded):
            return
        with open(recorded, encoding="utf-8") as handle:
            previous = handle.read().strip()
        if previous and self.same_directory(previous, hooks):
            if not self.dry_run:
                os.remove(recorded)
            self.say("would remove" if self.dry_run else "removed", self.state("previous-hooks-path"),
                     "it named this layer's own hooks directory; a pre-push must not run itself after itself")

    def keep_existing_hooks(self, current):
        """A project that already had hooks keeps them: ours run first, then its own.
        one adopting web project's pre-push ran gitleaks, a real secret scanner this layer does not
        have, and pointing core.hooksPath at our hooks dir switched it off without a word."""
        existing = os.path.join(self.project, current)
        kept = [name for name in HOOK_NAMES if os.path.isfile(os.path.join(existing, name))]
        if not kept:
            return
        self.put(self.state("previous-hooks-path"), (current + "\n").encode("utf-8"))
        self.say("note", self.state("previous-hooks-path"),
                 f"this project already had {', '.join(kept)} in {current}/ — they are kept and run after ours")
        installer = self.package_script_setting_hooks_path()
        if installer:
            self.say("note", "package.json",
                     f'its "{installer}" script sets core.hooksPath back to {current} — change that one word to '
                     f'{self.layout["hooks_dir"]} or the next install turns these checks off')

    def package_script_setting_hooks_path(self):
        """The npm script that resets core.hooksPath, if the project has one."""
        data = self.load_json("package.json") or {}
        for name, command in (data.get("scripts") or {}).items():
            if isinstance(command, str) and "core.hooksPath" in command:
                return name
        return None

    def secret_scan_tree(self):
        """The scanner's secret-literal group over every tracked file (the first-push scan). Returns the FAIL lines."""
        listed = git(self.project, "ls-files", "-z")
        files = [f for f in listed.split("\0") if f and os.path.isfile(self.path(f))]
        findings = []
        for start in range(0, len(files), 400):
            chunk = files[start:start + 400]
            done = subprocess.run([sys.executable, os.path.join(CHECKS_DIR, "check_rules.py"), "--platform", self.platform,
                                   "--only", ",".join(sorted(SECRET_IDS)), "--files", *chunk],
                                  cwd=self.project, capture_output=True, text=True)
            for line in done.stdout.splitlines():
                if line.startswith("FAIL ") and any(f":{sid}:" in line for sid in SECRET_IDS):
                    findings.append(line)
        return findings

    def check_agent_contexts(self):
        """Validate the instructions before writing. The Codex block opts a project into updates."""
        context = self.layout["context_file"]
        full = self.path(context)
        if os.path.isfile(full):
            self.block_span(read_bytes(full).decode("utf-8"), context)
        agents = self.path(AGENTS_FILE)
        if os.path.realpath(full) == os.path.realpath(agents):
            if self.codex:
                raise SystemExit("adopt.py: use separate Claude and Codex instruction files before enabling --codex")
            return
        if os.path.islink(agents) or (os.path.lexists(agents) and not os.path.isfile(agents)):
            if self.codex:
                raise SystemExit(f"adopt.py: {AGENTS_FILE} must be a regular file for --codex")
            return
        if os.path.isfile(agents):
            text = read_bytes(agents).decode("utf-8")
            if BLOCK_BEGIN in text or BLOCK_END in text or self.codex:
                self.codex = bool(self.block_span(text, AGENTS_FILE)) or self.codex
        if self.codex and os.path.isfile(self.path("AGENTS.override.md")):
            self.say("note", AGENTS_FILE, "AGENTS.override.md takes precedence here. Include the standards in that file too.")

    def migrate_module_kinds(self):
        """Rewrite a version-1 module-kinds.json (app / feature / shared) in the version-2 shape the
        module check reads (app / module / interface / shared): ``feature`` becomes ``module``."""
        import import_matrix  # beside the checks: the one reader of the kinds file
        relative = self.state("module-kinds.json")
        declared = self.load_json(relative)
        if not isinstance(declared, dict) or declared.get("version") == import_matrix.KINDS_VERSION:
            return
        text = json.dumps(import_matrix.migrated(declared), indent=2, ensure_ascii=False) + "\n"
        self.put(relative, text.encode("utf-8"), governed=False)   # the builder's file, not one the installer owns
        self.say("note", relative, "moved to the version-2 kinds (feature → module)")

    def run(self):
        clean_git_env()
        self.check_agent_contexts()
        self.install_checks()
        task_index = self.install_rule_references()
        self.migrate_module_kinds()
        self.install_hooks()
        self.remove_stale_governed()
        self.install_seeds()
        self.install_writing_guides()
        self.install_agent_contexts(task_index)
        self.bind_theme()
        self.write_ratchet_baseline()
        self.report_clones()
        if self.seeds or os.path.isfile(self.path(self.state("seeds.json"))):
            self.put_json(self.state("seeds.json"), dict(sorted(self.seeds.items())))
        self.set_hooks_path()
        secrets = []
        if self.first_adoption or self.secret_scan:
            secrets = self.secret_scan_tree()
            self.say("note", "secret scan", f"{len(secrets)} finding(s) over {'the tracked tree'}")
        return secrets


def ask_off(group, entries, ask=input, out=print):
    """One screen: the group's entries with a sentence each, one question, the names typed to switch off.
    Every default is on; an empty answer keeps them all. A name that is not in the list is said and asked again."""
    known = [name for name, _ in entries]
    out("")
    out(f"{group} — everything is ON unless you switch it off here (you can edit the config file later):")
    for name, sentence in entries:
        out(f"  {name:<24} {sentence}")
    while True:
        try:
            answer = ask(f"{group} to switch OFF (names separated by spaces; Enter keeps every one on): ").strip()
        except EOFError:
            answer = ""   # no more answers (a script's input ran out): keep every default on
        names = answer.replace(",", " ").split()
        unknown = [name for name in names if name not in known]
        if not unknown:
            return names
        out(f"  not in the list: {', '.join(unknown)} — the names are the ones shown above")


def ask_once(config, ask=input, out=print):
    """The on/off questions (E5.6), one screen per group, into the config. Called on the first adoption
    with a terminal, or by --init; never again after that."""
    out("Coast Engineering Standards — the switches. Each group is one question; Enter takes every default (on).")
    signatures = flatten_rows(json.loads(read_bytes(os.path.join(CHECKS_DIR, "rules_signatures.json"))))
    config["rules"]["off"] = ask_off("rules", [(row["id"], row.get("words", "")) for row in signatures], ask, out)
    config["seats"]["off"] = ask_off("seats", SEATS, ask, out)
    config["session_hooks"]["off"] = ask_off("session hooks", SESSION_HOOKS, ask, out)
    config["writing_guides"]["off"] = ask_off("writing guides", WRITING_GUIDES, ask, out)
    config["auto_update"] = ask_auto_update(ask, out)
    return config


def ask_auto_update(ask=input, out=print):
    """The self-update switch (config auto_update): on unless the answer is no."""
    out("")
    out("auto_update — at Claude Code startup, install same-major standards updates on a clean branch and commit them locally.")
    while True:
        try:
            answer = ask("Keep auto_update ON? (Enter or y keeps it on; n switches it off): ").strip().lower()
        except EOFError:
            answer = ""
        if answer in ("", "y", "yes"):
            return True
        if answer in ("n", "no"):
            return False
        out("  answer y or n")


def flatten_rows(document):
    """The signature rows in table order, one per id (the words are shared across platforms)."""
    return [row for row in document.get("signatures", []) if isinstance(row, dict) and row.get("id")]


def build_config(project, args, first_adoption):
    """The project's config for this run: the file merged over the defaults, the builder flags laid on,
    and — on --init, or a first adoption at a terminal without --yes — the answers to the questions."""
    try:
        config = config_table.load(project)
    except config_table.ConfigError as error:
        raise SystemExit(f"adopt.py: {error}")
    for key in ("owner", "product", "org"):
        value = getattr(args, key, None)
        if value is not None:
            config["owner"]["name" if key == "owner" else key] = value
    config_exists = os.path.isfile(config_table.config_path(project))
    asks = args.init or (first_adoption and not config_exists and not args.yes and not args.dry_run
                         and sys.stdin.isatty() and sys.stdout.isatty())
    if asks:
        ask_once(config)
    return config


CI_DIR = os.path.join(HERE, "ci")


def install_ci(project, platform, dry_run):
    """Copy the after-merge template for the platform into the project; the lines to report.
    A file already there with other contents is kept: it is the project's now."""
    if platform in ("ios", "macos"):
        source, target, mode = "ci_post_clone.sh", os.path.join("ci_scripts", "ci_post_clone.sh"), 0o755
        then = ("Xcode Cloud runs it after it clones: add a workflow in Xcode (Product > Xcode Cloud > Create Workflow) "
                "with a Branch Changes start condition on the default branch and Build and Test actions")
    else:
        source, target, mode = "main-check.yml", os.path.join(".github", "workflows", "coast-eng-standards-main-check.yml"), 0o644
        previous = os.path.join(".github", "workflows", "coast-main-check.yml")
        if os.path.isfile(os.path.join(project, previous)):
            return [f"ci: update {previous} from enforcement/ci/{source} and rename it to {target}. "
                    "No duplicate workflow installed. Check the runner label and runs.branch."]
        then = ("register a self-hosted runner with the label `coast-eng-standards` (Settings > Actions > Runners); "
                "replace the dependency installation step before enabling the workflow")
    with open(os.path.join(CI_DIR, source), "rb") as handle:
        wanted = handle.read()
    path = os.path.join(project, target)
    lines = []
    if os.path.exists(path):
        with open(path, "rb") as handle:
            if handle.read() != wanted:
                return [f"ci: kept {target} (it differs from the shipped template; compare with enforcement/ci/{source})"]
        lines.append(f"ci: {target} is current")
    else:
        if not dry_run:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as handle:
                handle.write(wanted)
            os.chmod(path, mode)
        lines.append(f"ci: {'would install' if dry_run else 'installed'} {target}; next, {then}")
    lines.append("ci: nothing was scheduled. Until a runner or a schedule this project set up runs the pending checks, run "
                 "`nightly.py pending` to see them and `nightly.py verify` before a deploy. A schedule is yours to add: "
                 "see enforcement/ci/nightly.launchd.plist.example and `nightly.py schedule --print`")
    return lines


def where_it_stands(project, platform, old_layout=False):
    """The read-only measurement of the project as it is (adoption_review.py), as printed lines.
    It runs the release's own checks in the project's folder and writes nothing. An installation
    in the old folder is read from there, so its module declarations and baselines count."""
    clean_git_env()
    env = dict(os.environ)
    if old_layout:
        env[layout_table.defaults()["env_prefix"] + "STATE_DIR"] = legacy_state.OLD
    done = subprocess.run([sys.executable, os.path.join(HERE, "adoption_review.py"), "--platform", platform],
                          cwd=project, capture_output=True, text=True, env=env)
    if done.returncode:
        return ["Where this project stands: NOT MEASURED. The measurement stopped: "
                + ((done.stderr or done.stdout).strip().splitlines() or ["no output"])[-1]]
    return done.stdout.splitlines()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Install the Coast Engineering Standards enforcement layer into a project, idempotently.")
    parser.add_argument("project", help="the project's root (a git repository)")
    parser.add_argument("--platform", choices=PLATFORMS, help="one word; default: the project's platform file in its state dir, else detected from its manifests")
    parser.add_argument("--checks-dir", metavar="PATH",
                        help="where the checks go, instead of the layout table's default (a project that already has a "
                             "folder the default folds into by case, scripts/ beside Scripts/, adopts with --checks-dir "
                             "scripts/checks); remembered in the state dir's layout.json for every later run")
    parser.add_argument("--codex", action="store_true", help="also maintain the standards section of the project's AGENTS.md for Codex")
    parser.add_argument("--dry-run", action="store_true", help="print what would change and write nothing")
    parser.add_argument("--init", action="store_true",
                        help="ask the on/off questions (rules, seats, session hooks, writing guides, auto_update) and write the answers to the config; "
                             "a first adoption at a terminal asks anyway, once")
    parser.add_argument("--yes", action="store_true", help="take every default without asking (everything on)")
    parser.add_argument("--owner", metavar="NAME", help="the builder's name, for every sentence that says who to ask (config owner.name)")
    parser.add_argument("--product", metavar="NAME", help="the product's name (config owner.product)")
    parser.add_argument("--org", metavar="NAME", help="the organisation's name (config owner.org)")
    parser.add_argument("--by", help="who is adopting (recorded in the baselines); default: git user.name")
    parser.add_argument("--today", help=argparse.SUPPRESS)
    parser.add_argument("--report-changes", action="store_true", help=argparse.SUPPRESS)  # self_update.py only
    parser.add_argument("--secret-scan", action="store_true", help="run the tracked-tree secret scan even after the first adoption")
    parser.add_argument("--jscpd-bin", help="a jscpd binary to use (default: JSCPD_BIN, PATH, then npx --no-install)")
    parser.add_argument("--release", metavar="VERSION",
                        help="install from a published release of the standards (e.g. 1.2.0, or 'latest') fetched into "
                             f"{CACHE_DIR} instead of from this copy; the way to adopt or upgrade without a clone")
    parser.add_argument("--lower-baselines", action="store_true",
                        help="write only the ratchet baseline from the tree as it stands: a count that fell is "
                             "lowered, one that rose is left and reported, nothing is installed. The answer to a push refused "
                             "for a count that fell; an agent may run it (it can only tighten)")
    parser.add_argument("--measure-tools", nargs="?", const="build,format,lint,tests", metavar="SEATS",
                        help="re-measure the tool baselines (build-warnings, format-findings, lint-findings, tests-missing). "
                             "A FIRST adoption measures them anyway; this forces it on a later run. SEATS narrows the work, "
                             "e.g. --measure-tools format,lint to re-measure without building")
    parser.add_argument("--ci", action="store_true",
                        help="also install the template that runs the whole battery after each merge: "
                             ".github/workflows/coast-eng-standards-main-check.yml (web, react-native, android, python) or "
                             "ci_scripts/ci_post_clone.sh (ios, macos). Never overwrites a file the project changed")
    args = parser.parse_args(argv)

    if args.release:
        try:
            version = releases.newest_version() if args.release == "latest" else args.release.lstrip("v")
        except releases.ReleaseError as error:
            raise SystemExit(f"adopt.py: {error}")
        if version != checks_version() or os.path.exists(os.path.join(STANDARDS_ROOT, ".git")):
            # Not this copy: fetch the release and let its own installer do the work.
            try:
                release_dir = releases.fetch_release(version)
            except releases.ReleaseError as error:
                raise SystemExit(f"adopt.py: {error}")
            forwarded, skip = [], False
            for word in (argv if argv is not None else sys.argv[1:]):
                if skip or word.startswith("--release="):
                    skip = False
                    continue
                if word == "--release":
                    skip = True
                    continue
                forwarded.append(word)
            print(f"adopt.py — installing Coast Engineering Standards {version} from {release_dir}")
            done = subprocess.run([sys.executable, os.path.join(release_dir, "enforcement", "adopt.py"), *forwarded])
            return done.returncode

    project = os.path.abspath(args.project)
    if not os.path.isdir(project):
        print(f"adopt.py: {project} is not a directory")
        return 2
    clean_git_env()
    top = git(project, "rev-parse", "--show-toplevel", check=False)
    if not top:
        print(f"adopt.py: {project} is not inside a git repository — git init first")
        return 2
    project = os.path.realpath(top)

    def check_before_move(settings, platform):
        if not args.platform and platform not in PLATFORMS:
            raise SystemExit("adopt.py: the old platform is unknown. Supply --platform before migrating.")
        previous = layout_table.load(project, overrides=settings["layout"])
        preview = Adoption(project, platform, True, args.by, _dt.date.today(), args.jscpd_bin, False,
                           layout=previous, config=settings)
        preview.codex = args.codex
        preview.check_agent_contexts()

    migrated = not args.lower_baselines and legacy_state.migrate(project, args.dry_run, check_before_move)
    if migrated and args.dry_run:
        old_platform = read_bytes(os.path.join(project, legacy_state.OLD, "platform")).decode("utf-8").strip()
        print("\n".join(where_it_stands(project, args.platform or old_platform, old_layout=True)))
        return 0
    layout = layout_table.load(project, overrides={"checks_dir": args.checks_dir})
    platform = args.platform
    platform_file = os.path.join(project, layout.state_file("platform"))
    if not platform and os.path.isfile(platform_file):
        platform = read_bytes(platform_file).decode("utf-8").strip()
    if not platform:
        platform = detect_platform(project)
    if platform not in PLATFORMS:
        print(f"adopt.py: could not tell the platform from the project's files — pass --platform one of {', '.join(PLATFORMS)}")
        return 2

    by = args.by or git(project, "config", "--get", "user.name", check=False) or os.environ.get("USER", "unknown")
    today = _dt.date.fromisoformat(args.today) if args.today else _dt.date.today()
    first_adoption = not os.path.isfile(platform_file)
    config = build_config(project, args, first_adoption)
    if args.lower_baselines and (args.init or args.measure_tools or args.secret_scan):
        print("adopt.py: --lower-baselines writes the ratchet baseline and nothing else — it takes no other switch")
        return 2
    adoption = Adoption(project, platform, args.dry_run, by, today, args.jscpd_bin, args.secret_scan,
                        "" if args.lower_baselines else args.measure_tools, layout, config)
    if args.lower_baselines:
        if adoption.first_adoption:
            print(f"adopt.py: {project} has not adopted the standards yet — adopt first, then --lower-baselines")
            return 2
        adoption.lower_baselines()
    else:
        adoption.codex = args.codex
        adoption.migrated = migrated
        secrets = adoption.run()
        if not args.dry_run and not secrets:
            # Keep generated internal reference files in Git metadata, never in the staged installation.
            command = [sys.executable, os.path.join(CHECKS_DIR, "project_docs.py"),
                       "--platform", platform, "--write"]
            reference = subprocess.run(command, cwd=project, capture_output=True, text=True)
            if reference.returncode:
                adoption.say("warning", "project reference", reference.stderr.strip() or "could not generate")
            else:
                adoption.say("note", "project reference", reference.stdout.strip())
        if args.ci:
            adoption.lines += install_ci(project, platform, args.dry_run)

    print(f"adopt.py — {project} ({platform}){' — DRY RUN, nothing written' if args.dry_run else ''}")
    for line in adoption.lines:
        print("  " + line)
    if args.lower_baselines:
        print(f"{adoption.changed} file(s) {'would change' if args.dry_run else 'changed'}. "
              f"Only the baselines were written; the version this project carries did not move.")
        return 0
    print(f"{adoption.changed} file(s) {'would change' if args.dry_run else 'changed'}. "
          f"Coast Engineering Standards {adoption.standards_commit} — the version this project now carries ({layout.state_file('standards-version')}).")
    if secrets:
        print("Secrets in the tracked tree — do not push until these are out of the history:")
        for line in secrets:
            print(line)
        return 1
    if args.dry_run:
        print("\n".join(where_it_stands(project, platform)))
    else:
        import shlex
        scanner = shlex.quote(os.path.join(adoption.layout["checks_dir"], "check_rules.py"))
        print(f"Before long builds, run from the project root: python3 {scanner} --preflight --platform {platform}")
        print("The checks are installed. That is not compliance: existing code is judged as it is next changed, the "
              "baselines above count what is already there, and the review of modules, interfaces, data boundaries, "
              "documentation, tests and ownership is still to do.")
        print("Installation alone does not verify pending changes. Review the diff and run the real commit hook.")
    if args.report_changes:
        print(json.dumps(adoption.written, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
