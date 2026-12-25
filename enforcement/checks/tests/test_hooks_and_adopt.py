"""Tests for the git hooks and adopt.py (enforcement tasks E1.7 and E2.2).

Every promise has a plant on a throwaway git repository shaped like an iOS
project: adopting twice changes nothing the second time; a seed the
builder edited survives a re-adopt while an unedited one takes the new
shipped version; the installed pre-commit hook refuses a staged
ui-string-literal and passes a clean file; commit-msg refuses an empty
subject and a long one; and the pre-push jscpd seat refuses a copied block that is not
in the baseline. The jscpd plant needs the pinned jscpd (enforcement/
TOOLCHAIN.md): JSCPD_BIN, PATH, or `npx --no-install`; when none of those
has it the test FAILS out loud — it never skips.

Run from the repo root:  python3 -m unittest discover -s enforcement/checks/tests
"""

import glob
import hashlib
import io
import datetime as _dt
import json
import os
import re
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from contextlib import redirect_stdout

CHECKS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENFORCEMENT_DIR = os.path.dirname(CHECKS_DIR)
REPO_ROOT = os.path.dirname(ENFORCEMENT_DIR)
sys.path.insert(0, ENFORCEMENT_DIR)

import adopt  # noqa: E402

BLOCK = "".join(f"    let value{i} = compute(input: {i}, scale: {i * 3})\n    total += value{i} * factor\n" for i in range(12))
CLEAN_VIEW = "import SwiftUI\nstruct HomeView: View { var body: some View { Text(Copy.title) } }\n"
PLANTED_VIEW = 'import SwiftUI\nstruct HomeView: View { var body: some View { Text("Welcome back to the app") } }\n'


# The package graph the stubbed `swift package describe` answers with: App owns One.swift and the
# view, Other owns Two.swift, AppTests depends on App alone — so a change in Other affects no test.
STUB_GRAPH = {"targets": [
    {"name": "App", "type": "library", "path": "Sources/App", "sources": ["One.swift", "Views/HomeView.swift"]},
    {"name": "Other", "type": "library", "path": "Sources/Other", "sources": ["Two.swift"], "target_dependencies": []},
    {"name": "AppTests", "type": "test", "path": "Tests/AppTests", "sources": ["AppTests.swift"], "target_dependencies": ["App"]},
]}


def shipped_ios_rules():
    with open(os.path.join(REPO_ROOT, "rules", "platform", "domain-rules-ios.md"), encoding="utf-8") as handle:
        return handle.read()


# No test reaches the network: the newest version and main's tarball default to files that are not there.
_offline = tempfile.TemporaryDirectory(prefix="coast-eng-standards-no-releases-")
NO_RELEASES = _offline.name


def clean_env(**overrides):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.pop("CLAUDECODE", None)
    env.update({"GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@x", "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@x",
                "COAST_STANDARDS_VERSION_URL": "file://" + os.path.join(NO_RELEASES, "CHECKS-VERSION"),
                "COAST_STANDARDS_MAIN_ARCHIVE": "file://" + os.path.join(NO_RELEASES, "main.tar.gz"),
                "COAST_STANDARDS_CACHE": os.path.join(NO_RELEASES, "cache")})
    for key, value in overrides.items():
        if value is None:
            env.pop(key, None)
        else:
            env[key] = value
    return env


def sh(cwd, *args, env=None):
    done = subprocess.run(args, cwd=cwd, capture_output=True, text=True, env=env or clean_env())
    if done.returncode != 0:
        raise RuntimeError(f"{args} failed:\n{done.stdout}\n{done.stderr}")
    return done.stdout.strip()


def find_jscpd():
    """The pinned jscpd, or None — the caller fails loudly."""
    candidates = [os.environ.get("JSCPD_BIN"), shutil.which("jscpd")]
    candidates += sorted(glob.glob("/private/tmp/claude-501/*/*/scratchpad/jscpd-home/node_modules/.bin/jscpd"))
    for candidate in candidates:
        if candidate and os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    probe = subprocess.run(["npx", "--no-install", "jscpd", "--version"], capture_output=True, text=True)
    if probe.returncode == 0:
        return "npx --no-install jscpd"
    return None


class Project:
    """A throwaway iOS-shaped git repository adopt.py installs into."""

    def __init__(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.realpath(self.dir.name)
        sh(self.path, "git", "init", "-q", "-b", "main")
        self.write("Package.swift", '// swift-tools-version:6.0\nimport PackageDescription\nlet package = Package(name: "App", platforms: [.iOS(.v17)])\n')
        self.write(".gitignore", ".build/\n")   # as every Swift package has it: a build folder is never staged by `git add -A`
        self.write("Sources/App/Views/HomeView.swift", CLEAN_VIEW)
        self.write("Sources/App/One.swift", "import Foundation\nfunc one(input: Int) -> Int {\n    var total = 0\n" + BLOCK + "    return total\n}\n")
        self.commit("start")

    def write(self, relative, content):
        full = os.path.join(self.path, relative)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as handle:
            handle.write(content)

    def read(self, relative):
        with open(os.path.join(self.path, relative), encoding="utf-8") as handle:
            return handle.read()

    def commit(self, message):
        sh(self.path, "git", "add", "-A")
        sh(self.path, "git", "-c", "core.hooksPath=.git/hooks", "commit", "-q", "-m", message)

    def adopt(self, *extra):
        out = io.StringIO()
        with redirect_stdout(out):
            # --yes: a first adoption at a terminal asks the on/off questions, and a developer runs these tests at one
            code = adopt.main([self.path, "--platform", "ios", "--by", "Tester", "--today", "2099-09-04", "--yes", *extra])
        return code, out.getvalue()

    def snapshot(self):
        """Every file outside .git with its checksum, plus the hooks path."""
        files = {}
        for root, dirs, names in os.walk(self.path):
            dirs[:] = [d for d in dirs if d not in (".git", "__pycache__")]
            for name in names:
                full = os.path.join(root, name)
                with open(full, "rb") as handle:
                    files[os.path.relpath(full, self.path)] = hashlib.sha256(handle.read()).hexdigest()
        hooks_path = subprocess.run(["git", "config", "--get", "core.hooksPath"], cwd=self.path, capture_output=True, text=True, env=clean_env())
        files["<core.hooksPath>"] = hooks_path.stdout.strip()  # exit 1 when unset is not an error here
        return files

    def scan(self, *args):
        """The project's own installed scanner, as the push runs it."""
        done = subprocess.run([sys.executable, os.path.join(self.path, ".coast-eng-standards/checks/check_rules.py"), *args,
                               "--platform", "ios", "--today", "2099-09-04"], cwd=self.path, capture_output=True, text=True, env=clean_env())
        return done.returncode, done.stdout + done.stderr

    def hook(self, name, *args, stdin="", env=None):
        done = subprocess.run(["sh", os.path.join(self.path, ".githooks", name), *args], cwd=self.path,
                              capture_output=True, text=True, input=stdin, env=env or clean_env())
        return done.returncode, done.stdout + done.stderr

    def cleanup(self):
        self.dir.cleanup()


class AdoptTests(unittest.TestCase):
    def setUp(self):
        self.project = Project()
        self.addCleanup(self.project.cleanup)

    def test_upgrade_moves_only_standards_files_and_preserves_project_decisions(self):
        project = self.project
        project.write(".coast/standards-version", "2.9.0\n")
        project.write(".coast/platform", "ios\n")
        project.write(".coast/config.json", json.dumps({
            "owner": {"name": "Kim"}, "full_checks": {"where": "after-merge"},
            "layout": {"checks_dir": ".coast/tools"}, "runs": {"branch": "coast-runs"}}))
        project.write(".coast/installed.json", '{"files":[".coast/tools/retired.py"]}')
        project.write(".coast/tools/retired.py", "# retired")
        project.write(".coast/previous-hooks-path", "custom-hooks")
        project.write(".coast/rules-exceptions.json", '{"exceptions":[]}')
        project.write(".coast/notes.txt", "Mac app")
        project.write(".claude/settings.json", '{"permissions":{"deny":["Edit(./.coast/**)", "Edit(./private/**)"]}}')
        before = project.snapshot()
        self.assertEqual(project.adopt("--dry-run")[0], 0)
        self.assertEqual(project.snapshot(), before)
        code, out = project.adopt()
        self.assertEqual(code, 0, out)
        self.assertEqual(os.listdir(os.path.join(project.path, ".coast")), ["notes.txt"])
        self.assertEqual(project.read(".coast/notes.txt"), "Mac app")
        state = ".coast-eng-standards/"
        self.assertTrue(project.read(state + "tools/check_rules.py"))
        self.assertFalse(os.path.exists(os.path.join(project.path, state + "tools/retired.py")))
        self.assertEqual(project.read(state + "previous-hooks-path"), "custom-hooks")
        self.assertEqual(project.read(state + "rules-exceptions.json"), '{"exceptions":[]}')
        settings = json.loads(project.read(state + "config.json"))
        self.assertEqual(settings["owner"]["name"], "Kim")
        self.assertEqual(settings["full_checks"]["where"], "after-merge")
        self.assertEqual(settings["runs"]["branch"], "coast-runs")
        deny = json.loads(project.read(".claude/settings.json"))["permissions"]["deny"]
        self.assertIn("Edit(./private/**)", deny)
        self.assertIn("Edit(./.coast-eng-standards/**)", deny)
        self.assertNotIn("Edit(./.coast/**)", deny)
        after = project.snapshot()
        self.assertEqual(project.adopt()[0], 0)
        self.assertEqual(project.snapshot(), after)

    def test_an_app_directory_is_not_an_installation_and_two_installations_cannot_be_combined(self):
        project = self.project
        project.write(".coast/config.json", "Mac app")
        self.assertEqual(project.adopt()[0], 0)
        self.assertEqual(project.read(".coast/config.json"), "Mac app")
        project.write(".coast/standards-version", "3.4.0")
        before = project.snapshot()
        with self.assertRaisesRegex(SystemExit, "two installations"):
            project.adopt()
        self.assertEqual(project.snapshot(), before)

    def test_old_manifest_cannot_move_files_through_a_symlink(self):
        project = self.project
        project.write(".coast/standards-version", "3.4.0")
        project.write(".coast/config.json", "{}")
        project.write(".coast/platform", "ios")
        project.write(".coast/installed.json", '{"files":[".coast/checks/data"]}')
        project.write("other/data", "untouched")
        os.symlink("../other", os.path.join(project.path, ".coast/checks"))
        with self.assertRaisesRegex(SystemExit, "without links"):
            project.adopt()
        self.assertEqual(project.read("other/data"), "untouched")
        self.assertFalse(os.path.exists(os.path.join(project.path, ".coast-eng-standards")))

    def test_a_project_with_a_scripts_folder_adopts_cleanly_into_the_state_dir(self):
        # E5.1: the checks live under the state dir, so nothing case-folds against a scripts/ folder
        # the project already has (the old .coast-eng-standards/checks landed inside it on a Mac and a Linux clone
        # found nothing). The report says nothing about it and the checks land where the layout says.
        self.project.write("scripts/deploy.sh", "#!/bin/sh\n")
        self.project.commit("a scripts folder")
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        self.assertNotIn("case-folding", out)
        self.assertTrue(os.path.isfile(os.path.join(self.project.path, ".coast-eng-standards/checks/check_rules.py")))
        self.assertEqual(sorted(os.listdir(os.path.join(self.project.path, "scripts"))), ["deploy.sh"])
        self.assertNotIn("Scripts", os.listdir(self.project.path))   # exists() would fold the case

    def test_a_version_one_module_kinds_file_is_rewritten_as_version_two(self):
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        self.project.write(".coast-eng-standards/module-kinds.json", json.dumps({"app": ["App"], "feature": ["Journal"], "shared": ["Core"]}))
        self.project.commit("an old kinds file")
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        self.assertIn("moved to the version-2 kinds", out)
        self.assertEqual(json.loads(self.project.read(".coast-eng-standards/module-kinds.json")),
                         {"version": 2, "app": ["App"], "module": ["Journal"], "interface": [], "shared": ["Core"]})
        self.project.commit("migrated")
        code, out = self.project.adopt()
        self.assertNotIn("module-kinds.json", out, "a version-2 file is left alone")

    def test_a_project_adopted_under_the_old_layout_is_moved_into_the_state_dir(self):
        # E5.1: a project adopted before 1.1.0 carries the checks under Scripts/ and the manifest names
        # them; the re-adopt puts them under the state dir and removes the old copies, folders included.
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        manifest = json.loads(self.project.read(".coast-eng-standards/installed.json"))
        old = [f.replace(".coast-eng-standards/checks/", "Scripts/checks/").replace(".coast-eng-standards/hooks/", "Scripts/hooks/") for f in manifest["files"]]
        for new, previous in zip(manifest["files"], old):
            if new != previous:
                target = os.path.join(self.project.path, previous)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                shutil.move(os.path.join(self.project.path, new), target)
        os.remove(os.path.join(self.project.path, ".coast-eng-standards/installed.json"))   # a pre-1.1.0 project has no manifest either
        self.assertTrue(os.path.isfile(os.path.join(self.project.path, "Scripts/checks/check_rules.py")))
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        self.assertIn("removed                Scripts/checks/check_rules.py — the layout moved it", out)
        self.assertFalse(os.path.exists(os.path.join(self.project.path, "Scripts")))
        self.assertTrue(os.path.isfile(os.path.join(self.project.path, ".coast-eng-standards/checks/check_rules.py")))
        self.assertTrue(os.path.isfile(os.path.join(self.project.path, ".coast-eng-standards/hooks/claude-hook.py")))
        self.assertNotIn("Scripts/", json.dumps(json.loads(self.project.read(".coast-eng-standards/installed.json"))))

    def test_adopting_twice_changes_nothing_the_second_time(self):
        code, first = self.project.adopt()
        self.assertEqual(code, 0, first)
        before = self.project.snapshot()
        self.assertIn(".coast-eng-standards/checks/check_rules.py", before)
        for hook in ("pre-commit", "pre-push", "commit-msg"):
            self.assertIn(f".githooks/{hook}", before)
            self.assertTrue(os.access(os.path.join(self.project.path, ".githooks", hook), os.X_OK))
        self.assertEqual(before["<core.hooksPath>"], ".githooks")
        self.assertEqual(self.project.read(".coast-eng-standards/platform").strip(), "ios")
        baseline = json.loads(self.project.read(".coast-eng-standards/ratchet-baseline.json"))
        ids = {entry["id"]: entry for entry in baseline["baselines"]}
        self.assertIn("spacing-literal", ids)
        self.assertEqual(ids["spacing-literal"]["deadline"], "2099-12-03")
        self.assertEqual(ids["spacing-literal"]["written"], "2099-09-04")
        self.assertEqual(ids["spacing-literal"]["by"], "Tester")
        claude_md = self.project.read("CLAUDE.md")
        self.assertIn("Rules enforced by a check", claude_md)
        self.assertIn("coast-standards: end", claude_md)
        self.assertIn("project_docs.py", claude_md)
        self.assertIn("MOD-14", self.project.read("docs/domain-rules.md"))
        self.assertIn("def inspect(", self.project.read(".coast-eng-standards/checks/deferred_work.py"))
        reference = self.project.read(".git/coast-eng-standards-gate/reference.json")
        self.assertIn("Sources/App/One.swift", reference)
        self.assertNotIn("reference.json", self.project.read(".coast-eng-standards/installed.json"))

        code, second = self.project.adopt()
        self.assertEqual(code, 0, second)
        self.assertEqual(self.project.snapshot(), before)
        self.assertIn("0 file(s) changed", second)
        self.assertNotIn("wrote", second.replace("would write", ""))

    def test_adoption_installs_the_claude_session_hooks_and_keeps_other_settings(self):
        self.project.write(".claude/settings.json", json.dumps({"permissions": {"allow": ["Bash(ls:*)"]}, "model": "opus"}))
        code, _ = self.project.adopt()
        self.assertEqual(code, 0)
        self.assertTrue(os.path.isfile(os.path.join(self.project.path, ".coast-eng-standards/hooks/claude-hook.py")))
        settings = json.loads(self.project.read(".claude/settings.json"))
        self.assertEqual(settings["permissions"]["allow"], ["Bash(ls:*)"], "the builder's own settings must survive")
        self.assertEqual(settings["model"], "opus")
        self.assertIn("Bash(git push --force*)", settings["permissions"]["deny"])
        self.assertIs(settings["disableAllHooks"], False)
        self.assertIn("PreToolUse", settings["hooks"])
        commands = json.dumps(settings["hooks"])
        for hook_id in ("governing-edit", "chained-cd", "infra-command", "no-verify", "force-push",
                        "scan-at-commit", "scan-on-edit", "unpushed-at-stop", "rules-at-start"):
            self.assertIn(hook_id, commands, f"the settings file must wire {hook_id}")
        self.assertIn(".coast-eng-standards/hooks/claude-hook.py", commands)

    def test_adoption_merges_the_deny_rules_in_front_of_the_projects_own_and_resets_disable_all_hooks(self):
        # E2.8: the permission layer travels with the hooks. The shipped deny rules are written once each, before
        # the project's own; the project's ask list is untouched; a builder's `disableAllHooks: true` becomes false.
        self.project.write(".claude/settings.json", json.dumps({
            "disableAllHooks": True,
            "permissions": {"deny": ["Bash(rm -rf *)", "Bash(git push --force*)"], "ask": ["Bash(npm publish *)"]}}))
        code, _ = self.project.adopt()
        self.assertEqual(code, 0)
        settings = json.loads(self.project.read(".claude/settings.json"))
        with open(os.path.join(REPO_ROOT, "enforcement", "hooks", "claude-settings.json"), encoding="utf-8") as handle:
            shipped = json.load(handle)["permissions"]["deny"]
        shipped = [adopt.layout_table.defaults().expand(rule) for rule in shipped]   # rendered, not copied (E5.1)
        deny = settings["permissions"]["deny"]
        self.assertEqual(deny[:len(shipped)], shipped)
        self.assertEqual(deny[len(shipped):], ["Bash(rm -rf *)"])
        self.assertEqual(settings["permissions"]["ask"], ["Bash(npm publish *)"])
        self.assertIs(settings["disableAllHooks"], False)
        before = self.project.snapshot()
        code, _ = self.project.adopt()
        self.assertEqual(code, 0)
        self.assertEqual(self.project.snapshot(), before, "a second run changes nothing")

    def test_codex_uses_the_same_local_rules_and_preserves_project_instructions_on_update(self):
        project = self.project
        project.write("AGENTS.md", "# Keep these decisions\n")
        self.assertEqual(project.adopt()[0], 0)
        self.assertEqual(project.read("AGENTS.md"), "# Keep these decisions\n")
        project.write("AGENTS.override.md", "Local override\n")
        before = project.snapshot()
        self.assertEqual(project.adopt("--codex", "--dry-run")[0], 0)
        self.assertEqual(project.snapshot(), before)
        code, out = project.adopt("--codex", "--checks-dir", "tools/checks")
        self.assertEqual(code, 0, out)
        self.assertIn("AGENTS.override.md takes precedence", out)
        text = project.read("AGENTS.md")
        self.assertTrue(text.startswith("# Keep these decisions\n"))
        for path in (".coast-eng-standards/rules/00-priority-rules.md", "docs/domain-rules.md", "06-"):
            self.assertIn(path, text)
            self.assertIn(path, project.read("CLAUDE.md"))
        self.assertIn('"tools/checks/own_checks.py" --worktree', text)
        guide = "10-development-environment.md"
        for instructions in (text, project.read("CLAUDE.md")):
            self.assertIn('"tools/checks/project_docs.py" --deferred', instructions)
            self.assertIn("original instructions", instructions)
            self.assertNotIn("before other work", instructions)
            self.assertRegex(instructions, r"01-working-style\.md.*routine engineering decisions")
            self.assertRegex(instructions, rf"{guide}.*temporary files")
            self.assertRegex(instructions, r"02-architecture-and-code\.md.*restructure")
            self.assertRegex(instructions, r"08-auditing-and-completeness\.md.*restructure")
        self.assertIn(guide, project.read(".coast-eng-standards/rules/00-priority-rules.md"))
        self.assertNotIn("{{", text)
        project.write("AGENTS.md", text.replace("tools/checks", "obsolete") + "\nMy notes below.\n")
        self.assertEqual(project.adopt()[0], 0)
        self.assertEqual(project.read("AGENTS.md"), text + "\nMy notes below.\n")
        self.assertEqual(project.read("AGENTS.override.md"), "Local override\n")

    def test_codex_refuses_an_incomplete_block_or_a_link_before_installing(self):
        project = self.project
        project.write(".coast/standards-version", "2.9.0")
        project.write(".coast/config.json", "{}")
        project.write(".coast/platform", "ios")
        project.write(".coast/installed.json", '{"files":[]}')
        project.write("AGENTS.md", "<!-- coast-standards: begin (incomplete) -->\nKeep this\n")
        before = project.snapshot()
        with self.assertRaisesRegex(SystemExit, "AGENTS.md"):
            project.adopt("--codex")
        self.assertEqual(project.snapshot(), before)
        os.rename(os.path.join(project.path, "AGENTS.md"), os.path.join(project.path, "personal.md"))
        os.symlink("personal.md", os.path.join(project.path, "AGENTS.md"))
        with self.assertRaisesRegex(SystemExit, "regular file"):
            project.adopt("--codex")
        self.assertIn("Keep this", project.read("personal.md"))

    def test_project_context_travels_with_the_rules_and_respects_the_layout(self):
        self.project.write(".coast-eng-standards/config.json", json.dumps({"layout": {
            "checks_dir": "tools/checks", "context_file": "guide/CLAUDE.md",
            "rules_document": "guide/web-rules.md"}}))
        self.project.write("guide/CLAUDE.md", "# Local project decisions\n")
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        block = self.project.read("guide/CLAUDE.md")
        self.assertIn("# Local project decisions", block)
        self.assertNotIn(REPO_ROOT, block)
        self.assertIn("@../.coast-eng-standards/rules/00-priority-rules.md", block)
        self.assertIn("@./web-rules.md", block)
        manifest = json.loads(self.project.read(".coast-eng-standards/installed.json"))["files"]
        for name in os.listdir(os.path.join(REPO_ROOT, "rules")):
            if not re.fullmatch(r"\d\d-.*\.md", name):
                continue
            relative = ".coast-eng-standards/rules/" + name
            self.assertIn(relative, manifest)
            with open(os.path.join(REPO_ROOT, "rules", name), encoding="utf-8") as handle:
                original = handle.read()
            local = self.project.read(relative)
            self.assertIn(original.splitlines()[0], local)
            self.assertNotIn("](../docs/", local)
            if not name.startswith("00-"):
                self.assertIn(name, block)
                self.assertIn(next(line.split(". ")[0] for line in original.splitlines()
                                   if line.startswith("Read this when")), block)
                self.assertNotIn("@" + "../" + relative, block)
        self.assertIn("Copyright", self.project.read(".coast-eng-standards/rules/LICENSE.md"))

    def test_installed_hook_reports_missing_rule_inputs_after_a_move(self):
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        event = json.dumps({"cwd": self.project.path, "hook_event_name": "SessionStart"})

        def start():
            return subprocess.run([sys.executable, ".coast-eng-standards/hooks/claude-hook.py", "rules-at-start"],
                                  cwd=self.project.path, input=event, text=True, capture_output=True,
                                  check=True, env=clean_env()).stdout

        self.assertIn("Read .coast-eng-standards/rules/00-priority-rules.md and docs/domain-rules.md", start())
        os.remove(os.path.join(self.project.path, ".coast-eng-standards/rules/03-security-owasp.md"))
        self.assertIn("missing rule files: .coast-eng-standards/rules/03-security-owasp.md", start())
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        self.assertNotIn("missing rule files:", start())

    def test_session_start_reads_the_number_adopt_wrote_into_claude_md(self):
        # The verifier is not installed into a project (it reads the standards repo), so the
        # session-start hook used to say "unknown" in every adopted repository. adopt.py writes
        # the number into the CLAUDE.md block; the hook reads it from there.
        code, _ = self.project.adopt()
        self.assertEqual(code, 0)
        block = self.project.read("CLAUDE.md")
        self.assertRegex(block, r"Rules enforced by a check: \d+ of \d+")
        event = json.dumps({"session_id": "t", "cwd": self.project.path, "hook_event_name": "SessionStart", "source": "startup"})
        done = subprocess.run([sys.executable, os.path.join(self.project.path, ".coast-eng-standards/hooks/claude-hook.py"), "rules-at-start"],
                              input=event, cwd=self.project.path, capture_output=True, text=True, env=clean_env())
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertRegex(done.stdout, r"rules enforced by a check: \d+ of \d+ in docs/domain-rules.md \(partly \d+")
        self.assertNotIn("unknown", done.stdout)

    def test_pre_push_builds_an_xcode_project_through_xcodebuild_with_warnings_as_errors(self):
        # An xcodegen app: no Package.swift, an .xcodeproj, a stub xcodebuild on PATH that records its arguments.
        os.remove(os.path.join(self.project.path, "Package.swift"))
        os.makedirs(os.path.join(self.project.path, "App.xcodeproj"), exist_ok=True)
        self.project.write(".coast-eng-standards/xcode-scheme", "App\n")
        self.project.commit("xcode layout")
        self.project.adopt()
        stub_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, stub_dir, True)
        record = os.path.join(stub_dir, "calls.txt")
        stub = os.path.join(stub_dir, "xcodebuild")
        with open(stub, "w", encoding="utf-8") as handle:
            handle.write("#!/bin/sh\necho \"$@\" >> " + json.dumps(record) + "\n"
                         "if [ \"$1\" = -list ]; then echo '{\"project\": {\"targets\": [\"App\"]}}'; fi\nexit 0\n")
        os.chmod(stub, 0o755)
        env = clean_env(PATH=stub_dir + os.pathsep + os.environ.get("PATH", ""))
        code, out = self.project.hook("pre-push", "--seat", "build", env=env)
        self.assertEqual(code, 0, out)
        with open(record, encoding="utf-8") as handle:
            calls = handle.read()
        self.assertIn("build", calls)
        self.assertIn("-scheme App", calls)
        self.assertIn("SWIFT_TREAT_WARNINGS_AS_ERRORS=YES", calls)
        self.assertNotIn("swift build", out)
        # No test target at all: measured as tests-missing 1, held with the deadline, and the
        # seat judges that instead of running a test action the project does not have.
        code, out = self.project.hook("pre-push", "--measure", "tests", env=env)
        self.assertEqual(code, 0, out)
        self.assertIn("MEASURE tests-missing 1", out)
        with unittest.mock.patch.dict(os.environ, {"PATH": env["PATH"]}):
            # Only the seats the stub stands in for: on a machine without swift-format or swiftlint
            # (Linux CI) the format and lint seats stop the measuring before the tests seat is reached.
            code, out = self.project.adopt("--measure-tools", "build,tests")
        self.assertEqual(code, 0, out)
        self.assertEqual(self._baseline_entries()["tests-missing"]["count"], 1)
        os.remove(record)
        code, out = self.project.hook("pre-push", "--seat", "tests", env=env)
        self.assertEqual(code, 0, out)
        self.assertIn("OK ratchet tests-missing: 1 reported, equal to the baseline", out)
        with open(record, encoding="utf-8") as handle:
            self.assertNotIn(" test ", " " + handle.read().replace("-list -json", "") + " ", "no test action ran")

    def _slow_swift_stub(self):
        """A `swift` stub whose test run takes STUB_SLEEP seconds, then exits with STUB_EXIT."""
        self.project.adopt()
        stub_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, stub_dir, True)
        stub = os.path.join(stub_dir, "swift")
        with open(stub, "w", encoding="utf-8") as handle:
            handle.write("#!/bin/sh\nif [ \"$1\" = package ]; then echo '" + json.dumps(STUB_GRAPH) + "'; exit 0; fi\n"
                         "sleep \"${STUB_SLEEP:-0}\"\nexit \"${STUB_EXIT:-0}\"\n")
        os.chmod(stub, 0o755)
        return clean_env(PATH=stub_dir + os.pathsep + os.environ.get("PATH", ""))

    def test_a_test_run_has_no_time_limit_and_its_own_exit_status_is_the_verdict(self):
        # A run that takes a few seconds passes, and one that fails is refused with its own status.
        # Nothing stops a run for taking long, and a project config that still carries the removed
        # `tests_deadline_seconds` key neither shortens the run nor adds a message.
        env = self._slow_swift_stub()
        config = json.loads(self.project.read(".coast-eng-standards/config.json"))
        config["tests_deadline_seconds"] = 1
        self.project.write(".coast-eng-standards/config.json", json.dumps(config))
        env["STUB_SLEEP"] = "3"
        code, out = self.project.hook("pre-push", "--seat", "tests", env=env)
        self.assertEqual(code, 0, out)
        self.assertIn("gate: tests", out)
        self.assertNotIn("deadline", out)
        self.assertNotIn("killed", out)
        env["STUB_EXIT"] = "1"
        code, out = self.project.hook("pre-push", "--seat", "tests", env=env)
        self.assertNotEqual(code, 0, out)
        self.assertNotIn("deadline", out)

    def test_adoption_binds_an_existing_theme_file_so_it_is_not_a_second_theme(self):
        self.project.write("Sources/App/DesignSystem/Theme.swift", "import SwiftUI\nenum Theme { static let accent = Color.accentColor }\n")
        self.project.commit("a theme")
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        bindings = json.loads(self.project.read(".coast-eng-standards/paths.json"))
        self.assertEqual(bindings["platforms"]["ios"]["classes"]["theme"], ["Sources/App/DesignSystem/Theme.swift"])
        self.assertEqual(bindings["platforms"]["ios"]["classes"]["ui_lib"], ["Sources/App/DesignSystem/**"])
        code, out = self.project.hook("pre-push", "--seat", "rules-scan")
        self.assertNotIn("second-theme-file", out)
        # a re-adopt leaves the builder's file alone while the theme file it names exists
        self.project.write("Elsewhere.swift", "import SwiftUI\n")
        self.project.write(".coast-eng-standards/paths.json", json.dumps({"platforms": {"ios": {"classes": {"theme": ["Elsewhere.swift"]}}}}))
        self.project.adopt()
        self.assertIn("Elsewhere.swift", self.project.read(".coast-eng-standards/paths.json"))

    def test_a_re_adopt_binds_a_theme_file_that_moved_and_keeps_the_builders_other_classes(self):
        # criterion: when the bound theme file no longer exists, a re-adopt records where it is now
        theme = "import SwiftUI\nenum Theme { static let accent = Color.accentColor }\n"
        self.project.write("Sources/App/DesignSystem/Theme.swift", theme)
        self.project.commit("a theme")
        self.project.adopt()
        bindings = json.loads(self.project.read(".coast-eng-standards/paths.json"))
        bindings["platforms"]["ios"]["classes"]["plans"] = ["plans/**"]
        self.project.write(".coast-eng-standards/paths.json", json.dumps(bindings))
        os.remove(os.path.join(self.project.path, "Sources/App/DesignSystem/Theme.swift"))
        self.project.write("Modules/Sources/DesignSystem/Theme.swift", theme)
        self.project.commit("the theme moves into a module")
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        classes = json.loads(self.project.read(".coast-eng-standards/paths.json"))["platforms"]["ios"]["classes"]
        self.assertEqual(classes["theme"], ["Modules/Sources/DesignSystem/Theme.swift"])
        self.assertEqual(classes["ui_lib"], ["Modules/Sources/DesignSystem/**"])
        self.assertEqual(classes["plans"], ["plans/**"])
        code, out = self.project.hook("pre-push", "--seat", "rules-scan")
        self.assertNotIn("second-theme-file", out)

    def _push_refs(self, base, tip):
        return f"refs/heads/main {tip} refs/heads/main {base}\n"

    def test_a_push_of_documents_alone_skips_every_code_seat(self):
        self.project.adopt()
        self.project.commit("adopt")
        base = sh(self.project.path, "git", "rev-parse", "HEAD")
        self.project.write("docs/internal-note.md", "# A note\n\nNothing here is code.\n")
        self.project.write("README.md", "prose\n")
        self.project.commit("two documents")
        tip = sh(self.project.path, "git", "rev-parse", "HEAD")
        overrides, record = self._stub_tools()
        code, out = self.project.hook("pre-push", "--seat", "build,tests,lint,format,rules-scan,jscpd,doc-comments",
                                      stdin=self._push_refs(base, tip), env=clean_env(**overrides))
        self.assertEqual(code, 0, out)
        self.assertIn("gate: scope none — documents and plans only", out)
        for seat in ("build", "tests", "lint", "format", "jscpd", "doc-comments", "rules-scan (tree + ratchets)"):
            self.assertIn(f"gate: {seat} SKIPPED — no code changed", out)
        self.assertIn("gate: rules-scan (added since", out, "the diff scan still reads the pushed lines")
        self.assertFalse(os.path.exists(record), "no tool ran")
        # The environment word runs everything regardless.
        code, out = self.project.hook("pre-push", "--seat", "build", stdin=self._push_refs(base, tip),
                                      env=clean_env(COAST_STANDARDS_SCOPE="all", **overrides))
        self.assertEqual(code, 0, out)
        self.assertIn("gate: scope all — everything", out)
        self.assertIn("gate: build (warnings-as-errors)", out)

    def test_a_push_of_work_branches_only_runs_no_check(self):
        # 1.17.0: a work branch is a backup of work in progress, pushed compiling or not;
        # the push to the default branch judges every commit it brings in.
        self.project.adopt()
        self.project.commit("adopt")
        base = sh(self.project.path, "git", "rev-parse", "HEAD")
        self.project.write("Sources/App/Views/FeatureView.swift", PLANTED_VIEW.replace("HomeView", "FeatureView"))
        self.project.commit("a feature with a planted finding")
        tip = sh(self.project.path, "git", "rev-parse", "HEAD")
        overrides, record = self._stub_tools()
        work = f"refs/heads/lane/one {tip} refs/heads/lane/one {base}\n"
        code, out = self.project.hook("pre-push", stdin=work, env=clean_env(**overrides))
        self.assertEqual(code, 0, out)
        self.assertIn("gate: work branches only — no check runs", out)
        self.assertNotIn("gate: rules-scan", out)
        self.assertNotIn("gate: jscpd", out)
        self.assertNotIn("FeatureView.swift", out, "the planted finding is for the push to main")
        self.assertFalse(os.path.exists(record), "no tool ran")
        # A push that names main alongside the work branch runs the full battery.
        both = work + self._push_refs(base, tip)
        code, out = self.project.hook("pre-push", "--seat", "build", stdin=both, env=clean_env(**overrides))
        self.assertNotIn("no check runs", out)
        self.assertIn("gate: build", out)

    def test_a_scoped_push_rebuilds_the_affected_targets_and_runs_their_tests(self):
        overrides, record = self._stub_tools()
        self.project.write("Sources/Other/Two.swift", "import Foundation\nlet two = 2\n")
        self.project.adopt()
        baseline = json.loads(self.project.read(".coast-eng-standards/ratchet-baseline.json"))
        baseline["baselines"].append({"id": "build-warnings", "count": 3, "deadline": "2099-12-03", "written": "2099-09-04",
                                      "by": "Tester", "moves": [], "files": {"Sources/App/One.swift": 2, "Sources/Other/Two.swift": 1}})
        self.project.write(".coast-eng-standards/ratchet-baseline.json", json.dumps(baseline))
        self.project.commit("adopt")
        base = sh(self.project.path, "git", "rev-parse", "HEAD")
        self.project.write("Sources/App/One.swift", self.project.read("Sources/App/One.swift") + "// touched\n")
        self.project.commit("a change in App")
        tip = sh(self.project.path, "git", "rev-parse", "HEAD")
        # The stub prints One.swift's two warnings: equal over the files App owns; Two.swift's one is untouched.
        code, out = self.project.hook("pre-push", "--seat", "build,tests", stdin=self._push_refs(base, tip), env=clean_env(STUB_WARNINGS="2", **overrides))
        self.assertEqual(code, 0, out)
        self.assertIn("gate: scope files — 1 code file(s) in App; affected: App, AppTests", out)
        self.assertIn("gate: build (warnings ratchet, the affected targets rebuilt: App)", out)
        self.assertIn("OK ratchet build-warnings: 2 reported over the 2 file(s) this push measured, equal to the baseline", out)
        self.assertIn("gate: tests (AppTests)", out)
        with open(record, encoding="utf-8") as handle:
            calls = handle.read()
        self.assertIn("swift test --filter ^(AppTests)\\.", calls)
        self.assertNotIn("-warnings-as-errors", calls)
        # A third warning in the changed file refuses and names it.
        code, out = self.project.hook("pre-push", "--seat", "build", stdin=self._push_refs(base, tip), env=clean_env(STUB_WARNINGS="3", **overrides))
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL ratchet Sources/App/One.swift:0:build-warnings: 3 reported, 2 in the baseline", out)
        # A change in Other: no test target depends on it, so the tests seat says so and runs nothing.
        self.project.write("Sources/Other/Two.swift", "import Foundation\nlet two = 22\n")
        self.project.commit("a change in Other")
        other = sh(self.project.path, "git", "rev-parse", "HEAD")
        os.remove(record)
        code, out = self.project.hook("pre-push", "--seat", "tests", stdin=self._push_refs(tip, other), env=clean_env(**overrides))
        self.assertEqual(code, 0, out)
        self.assertIn("gate: tests SKIPPED — no test target depends on what changed (Other)", out)
        with open(record, encoding="utf-8") as handle:
            self.assertNotIn("swift test", handle.read(), "only the package graph was read; no test ran")
        # Without the per-file map the build runs whole, and says what enables the scoped run.
        for entry in baseline["baselines"]:
            entry.pop("files", None)
        self.project.write(".coast-eng-standards/ratchet-baseline.json", json.dumps(baseline))
        code, out = self.project.hook("pre-push", "--seat", "build", stdin=self._push_refs(tip, other), env=clean_env(STUB_WARNINGS="3", **overrides))
        self.assertEqual(code, 0, out)
        self.assertIn("has no per-file map, so every own target is rebuilt", out)
        self.assertIn("gate: build (warnings ratchet, the package's own targets rebuilt)", out)

    def test_the_linter_reads_only_the_changed_files_of_a_scoped_push(self):
        overrides, record = self._stub_tools()
        self.project.adopt()
        baseline = json.loads(self.project.read(".coast-eng-standards/ratchet-baseline.json"))
        baseline["baselines"].append({"id": "lint-findings", "count": 9, "deadline": "2099-12-03", "written": "2099-09-04",
                                      "by": "Tester", "moves": [], "files": {"Sources/App/One.swift": 4, "Sources/App/Views/HomeView.swift": 5}})
        self.project.write(".coast-eng-standards/ratchet-baseline.json", json.dumps(baseline))
        self.project.commit("adopt")
        base = sh(self.project.path, "git", "rev-parse", "HEAD")
        self.project.write("Sources/App/One.swift", self.project.read("Sources/App/One.swift") + "// touched\n")
        self.project.commit("a change")
        tip = sh(self.project.path, "git", "rev-parse", "HEAD")
        code, out = self.project.hook("pre-push", "--seat", "lint,format", stdin=self._push_refs(base, tip), env=clean_env(STUB_LINT="4", **overrides))
        self.assertEqual(code, 0, out)
        self.assertIn("gate: lint (findings ratchet, 1 changed file(s))", out)
        self.assertIn("OK ratchet lint-findings: 4 reported over the 1 file(s) this push measured, equal to the baseline", out)
        self.assertIn("gate: format (strict, 1 changed file(s))", out, "no format entry: strict, on the changed file")
        with open(record, encoding="utf-8") as handle:
            calls = handle.read()
        self.assertIn("swiftlint lint --strict --quiet --force-exclude Sources/App/One.swift", calls)
        self.assertNotIn("HomeView.swift", calls)
        code, out = self.project.hook("pre-push", "--seat", "lint", stdin=self._push_refs(base, tip), env=clean_env(STUB_LINT="5", **overrides))
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL ratchet Sources/App/One.swift:0:lint-findings: 5 reported, 4 in the baseline", out)

    def _scoped_project(self, platform, files, change):
        """A project of the platform adopted, with `files` committed, then `change` (path → text)
        committed on top; returns (base, tip) shas."""
        os.remove(os.path.join(self.project.path, "Package.swift"))
        for relative in list(self.project.snapshot()):
            if relative.startswith("Sources/") and os.path.isfile(os.path.join(self.project.path, relative)):
                os.remove(os.path.join(self.project.path, relative))
        for relative, text in files.items():
            self.project.write(relative, text)
        self.project.commit("shape")
        out = io.StringIO()
        with redirect_stdout(out):
            code = adopt.main([self.project.path, "--platform", platform, "--by", "Tester", "--today", "2099-09-04", "--yes"])
        self.assertEqual(code, 0, out.getvalue())
        self.project.commit("adopt")
        base = sh(self.project.path, "git", "rev-parse", "HEAD")
        for relative, text in change.items():
            self.project.write(relative, text)
        self.project.commit("the change")
        return base, sh(self.project.path, "git", "rev-parse", "HEAD")

    def _stub(self, name, script):
        stub_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, stub_dir, True)
        record = os.path.join(stub_dir, "calls.txt")
        with open(os.path.join(stub_dir, name), "w", encoding="utf-8") as handle:
            handle.write("#!/bin/sh\necho \"" + name + " $@\" >> " + json.dumps(record) + "\n" + script)
        os.chmod(os.path.join(stub_dir, name), 0o755)
        return {"PATH": stub_dir + os.pathsep + os.environ.get("PATH", "")}, record

    def test_an_android_push_builds_the_affected_gradle_modules_and_formats_the_changed_files(self):
        base, tip = self._scoped_project("android", {
            "settings.gradle": "include ':app', ':core'\n",
            "app/build.gradle": "apply plugin: 'com.android.application'\nkotlinOptions { allWarningsAsErrors = true }\ndependencies { implementation project(':core') }\n",
            "core/build.gradle": "apply plugin: 'com.android.library'\n",
            "core/src/main/kotlin/Core.kt": "class Core\n",
            "app/src/main/kotlin/Main.kt": "class Main\n",
        }, {"app/src/main/kotlin/Main.kt": "class Main { val x = 1 }\n"})
        self.project.write("gradlew", "#!/bin/sh\necho \"gradlew $@\" >> " + json.dumps(os.path.join(self.project.path, "gradle-calls.txt")) + "\nexit 0\n")
        os.chmod(os.path.join(self.project.path, "gradlew"), 0o755)
        overrides, record = self._stub("ktlint", "exit 0\n")
        code, out = self.project.hook("pre-push", "--seat", "build,format", stdin=self._push_refs(base, tip), env=clean_env(**overrides))
        self.assertEqual(code, 0, out)
        self.assertIn("affected modules: :app", out)
        with open(os.path.join(self.project.path, "gradle-calls.txt"), encoding="utf-8") as handle:
            self.assertIn("gradlew --quiet :app:build", handle.read())
        self.assertIn("gate: format (1 changed file(s))", out)
        with open(record, encoding="utf-8") as handle:
            self.assertEqual(handle.read().strip(), "ktlint app/src/main/kotlin/Main.kt")

    def test_a_web_push_hands_the_changed_files_to_jest(self):
        base, tip = self._scoped_project("web", {
            "package.json": json.dumps({"name": "site", "scripts": {"test": "jest"}}),
            "src/one.ts": "export const one = 1;\n",
            "src/two.ts": "export const two = 2;\n",
        }, {"src/one.ts": "export const one = 11;\n"})
        overrides, record = self._stub("npm", "exit 0\n")
        code, out = self.project.hook("pre-push", "--seat", "tests", stdin=self._push_refs(base, tip), env=clean_env(**overrides))
        self.assertEqual(code, 0, out)
        self.assertIn("gate: tests (jest --findRelatedTests, 1 changed file(s))", out)
        with open(record, encoding="utf-8") as handle:
            self.assertEqual(handle.read().strip(), "npm test --silent -- --passWithNoTests --findRelatedTests src/one.ts")

    def _vitest_project(self):
        """A web project whose test script is vitest, with a test file and two sources; returns
        (base, tip) where tip changes src/one.ts."""
        return self._scoped_project("web", {
            "package.json": json.dumps({"name": "site", "scripts": {"test": "vitest"}}),
            "src/one.ts": "export const one = 1;\n",
            "src/two.ts": "export const two = 2;\n",
            "tests/a.test.ts": "import { one } from '../src/one';\n",
        }, {"src/one.ts": "export const one = 11;\n"})

    # A stub `npx` that records its arguments and fails as vitest does while STUB_FAIL is set.
    FAILING_VITEST = ("if [ -n \"${STUB_FAIL:-}\" ]; then\n"
                      "  printf ' FAIL  tests/a.test.ts > a name\\nError: Test timed out in 30000ms.\\n'\n"
                      "  exit 1\nfi\nexit 0\n")

    def _calls(self, record):
        with open(record, encoding="utf-8") as handle:
            return [line.strip() for line in handle if line.strip()]

    def test_a_refused_push_keeps_its_whole_output_and_ends_with_what_failed(self):
        # Criterion: a refused push names its failing tests on its last lines and keeps the
        # whole output in a file, so nobody runs the suite again to learn what failed.
        base, tip = self._vitest_project()
        overrides, _ = self._stub("npx", self.FAILING_VITEST)
        code, out = self.project.hook("pre-push", "--seat", "tests", stdin=self._push_refs(base, tip),
                                      env=clean_env(STUB_FAIL="1", **overrides))
        self.assertNotEqual(code, 0, out)
        tail = out[out.index("gate: REFUSED. What failed:"):]
        self.assertIn(" FAIL  tests/a.test.ts > a name", tail)
        self.assertIn("Test timed out in 30000ms", tail)
        log = os.path.join(self.project.path, ".git", "coast-eng-standards-gate", "last-push.log")
        self.assertIn(f"the whole output of this push is in {log}", tail)
        with open(log, encoding="utf-8") as handle:
            self.assertIn("gate: tests (vitest related, 1 changed file(s))", handle.read())

    def test_a_passing_push_prints_no_refusal_summary(self):
        # Criterion (negative): a green push ends as before, with no failure summary.
        base, tip = self._vitest_project()
        overrides, _ = self._stub("npx", self.FAILING_VITEST)
        code, out = self.project.hook("pre-push", "--seat", "tests", stdin=self._push_refs(base, tip),
                                      env=clean_env(**overrides))
        self.assertEqual(code, 0, out)
        self.assertNotIn("REFUSED", out)
        self.assertIn("gate: selected checks finished", out)
        self.assertNotIn("every check green", out)

    def test_a_retry_runs_only_the_failed_test_files_and_what_changed_since(self):
        # Criterion: after a refused push, the next push to the same remote tip runs the test
        # files that failed plus the tests the new changes reach, not the whole related set.
        base, tip = self._vitest_project()
        overrides, record = self._stub("npx", self.FAILING_VITEST)
        temporary = tempfile.TemporaryDirectory(prefix="other tasks ")
        self.addCleanup(temporary.cleanup)
        overrides["TMPDIR"] = temporary.name
        neighbor = "coast-eng-standards-scope.keep"
        os.mkdir(os.path.join(temporary.name, neighbor))
        code, out = self.project.hook("pre-push", "--seat", "tests", stdin=self._push_refs(base, tip),
                                      env=clean_env(STUB_FAIL="1", **overrides))
        self.assertNotEqual(code, 0, out)
        self.assertEqual(os.listdir(temporary.name), [neighbor], "a refusal cleans up only its own files")
        self.project.write("src/two.ts", "export const two = 22;\n")
        self.project.commit("the fix")
        fixed = sh(self.project.path, "git", "rev-parse", "HEAD")
        code, out = self.project.hook("pre-push", "--seat", "tests", stdin=self._push_refs(base, fixed),
                                      env=clean_env(**overrides))
        self.assertEqual(code, 0, out)
        self.assertIn(f"a retry of {tip[:8]} runs the 1 test file(s) that failed there", out)
        self.assertEqual(os.listdir(temporary.name), [neighbor], "a retry leaves no temporary listing")
        self.assertEqual(self._calls(record)[-1],
                         "npx --no-install vitest related --run --passWithNoTests src/two.ts tests/a.test.ts")
        self.assertFalse(os.path.exists(os.path.join(self.project.path, ".git", "coast-eng-standards-gate", "failed-tests")),
                         "a passing run clears the record")
        # With the record cleared, the next push runs its full related scope again.
        code, out = self.project.hook("pre-push", "--seat", "tests", stdin=self._push_refs(base, fixed),
                                      env=clean_env(**overrides))
        self.assertEqual(code, 0, out)
        self.assertNotIn("a retry of", out)
        self.assertEqual(self._calls(record)[-1],
                         "npx --no-install vitest related --run --passWithNoTests src/one.ts src/two.ts")

    def test_a_retry_against_a_moved_remote_runs_the_full_scope(self):
        # Criterion (negative): when the remote tip is not the one the failure was recorded
        # against, nothing is trusted and the whole related set runs.
        base, tip = self._vitest_project()
        overrides, record = self._stub("npx", self.FAILING_VITEST)
        self.project.hook("pre-push", "--seat", "tests", stdin=self._push_refs(base, tip),
                          env=clean_env(STUB_FAIL="1", **overrides))
        self.project.write("src/two.ts", "export const two = 22;\n")
        self.project.commit("more")
        later = sh(self.project.path, "git", "rev-parse", "HEAD")
        code, out = self.project.hook("pre-push", "--seat", "tests", stdin=self._push_refs(tip, later),
                                      env=clean_env(**overrides))
        self.assertEqual(code, 0, out)
        self.assertNotIn("a retry of", out)
        self.assertEqual(self._calls(record)[-1],
                         "npx --no-install vitest related --run --passWithNoTests src/two.ts")

    def test_a_python_push_runs_the_test_files_the_change_reaches(self):
        base, tip = self._scoped_project("python", {
            "pkg/__init__.py": "",
            "pkg/a.py": "def a():\n    return 1\n",
            "pkg/lonely.py": "def lonely():\n    return 2\n",
            "tests/__init__.py": "",
            "tests/test_a.py": "import unittest\nfrom pkg.a import a\n\n\nclass ATests(unittest.TestCase):\n    def test_a(self):\n        self.assertEqual(a(), 1)\n",
            "tests/test_other.py": "import unittest\n\n\nclass OtherTests(unittest.TestCase):\n    def test_other(self):\n        self.assertTrue(True)\n",
        }, {"pkg/a.py": "def a():\n    return 1  # touched\n"})
        code, out = self.project.hook("pre-push", "--seat", "tests", stdin=self._push_refs(base, tip))
        self.assertEqual(code, 0, out)
        self.assertIn("1 test file(s) reached by the change", out)
        self.assertTrue("Ran 1 test" in out or "1 passed" in out, out)
        self.assertNotIn("test_other", out)
        self.project.write("pkg/lonely.py", "def lonely():\n    return 3\n")
        self.project.commit("lonely")
        lonely = sh(self.project.path, "git", "rev-parse", "HEAD")
        code, out = self.project.hook("pre-push", "--seat", "tests", stdin=self._push_refs(tip, lonely))
        self.assertEqual(code, 0, out)
        self.assertIn("gate: tests SKIPPED — no test file imports what changed", out)

    # ------------------------------------------------------------ the team model: --own, --full, after-merge

    # `npx` and `npm` stand-ins: eslint fails while STUB_LINT_FAIL is set, a test run while STUB_TEST_FAIL is.
    WEB_STUB = ("case \"$*\" in *vitest*|test*) if [ -n \"${STUB_NO_TESTS:-}\" ]; then "
                "echo 'No test files found, exiting with code 0'; exit 0; fi ;; esac\n"
                "case \"$*\" in\n"
                "  *eslint*) if [ -n \"${STUB_LINT_FAIL:-}\" ]; then echo 'src/one.ts'; echo '  1:1  error  stubbed  no-x'; exit 1; fi ;;\n"
                "  *vitest*|test*) if [ -n \"${STUB_TEST_FAIL:-}\" ]; then printf ' FAIL  tests/a.test.ts > a name\\n'; exit 1; fi ;;\n"
                "esac\nexit 0\n")

    def _web_stubs(self):
        stub_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, stub_dir, True)
        record = os.path.join(stub_dir, "calls.txt")
        for name in ("npx", "npm"):
            with open(os.path.join(stub_dir, name), "w", encoding="utf-8") as handle:
                handle.write("#!/bin/sh\necho \"" + name + " $@\" >> " + json.dumps(record) + "\n" + self.WEB_STUB)
            os.chmod(os.path.join(stub_dir, name), 0o755)
        own_tmp = tempfile.mkdtemp()   # the machine lock and the hook's scratch files stay in the test's own folder
        self.addCleanup(shutil.rmtree, own_tmp, True)
        return {"PATH": stub_dir + os.pathsep + os.environ.get("PATH", ""), "TMPDIR": own_tmp}, record

    def _web_project(self):
        return self._scoped_project("web", {
            "package.json": json.dumps({"name": "site", "scripts": {"test": "vitest"}}),
            "tsconfig.json": json.dumps({"compilerOptions": {"strict": True}}),
            "src/one.ts": "export const one = 1;\n",
            "src/two.ts": "export const two = 2;\n",
            "tests/a.test.ts": "import { one } from '../src/one';\n",
            "tests/one.test.ts": "import { one } from '../src/one';\n",
        }, {"src/one.ts": "export const one = 11;\n"})

    def _listing(self, *paths):
        handle, path = tempfile.mkstemp()
        self.addCleanup(os.remove, path)
        with os.fdopen(handle, "w", encoding="utf-8") as listing:
            listing.write("".join(p + "\n" for p in paths))
        return path

    def _set_config(self, **sections):
        config = json.loads(self.project.read(".coast-eng-standards/config.json"))
        config.update(sections)
        self.project.write(".coast-eng-standards/config.json", json.dumps(config))

    def test_own_mode_runs_every_piece_on_the_listed_files_and_times_each(self):
        self._web_project()
        gate = os.path.join(self.project.path, ".git", "coast-eng-standards-gate")
        for earlier in ("failed-tests", "last-push.log"):   # left by the setup's own pushes and checks
            if os.path.exists(os.path.join(gate, earlier)):
                os.remove(os.path.join(gate, earlier))
        overrides, record = self._web_stubs()
        listing = self._listing("src/one.ts", "src/gone.ts")
        code, out = self.project.hook("pre-push", "--own", listing,
                                      env=clean_env(STUB_LINT_FAIL="1", STUB_TEST_FAIL="1", **overrides))
        self.assertEqual(code, 1, out)
        for piece, result in (("format", "ok"), ("lint", "failed"), ("types", "ok"), ("tests", "failed")):
            self.assertRegex(out, rf"(?m)^gate-time {piece} \d+ {result}$")
            self.assertEqual(len(re.findall(rf"(?m)^gate-time {piece} ", out)), 1, f"one line for {piece}")
        self.assertEqual(self._calls(record), [
            "npx --no-install prettier --check --ignore-unknown src/one.ts",
            "npx --no-install eslint --max-warnings 0 src/one.ts",
            "npx --no-install tsc --noEmit --incremental --tsBuildInfoFile node_modules/.cache/coast-eng-standards/own.tsbuildinfo",
            "npx --no-install vitest run --passWithNoTests tests/one.test.ts"])
        for absent in ("rules-scan", "jscpd", "REFUSED", "another push"):
            self.assertNotIn(absent, out)
        self.assertFalse(os.path.exists(os.path.join(self.project.path, ".git", "coast-eng-standards-gate", "failed-tests")),
                         "the finish-time check leaves the push's retry record alone")
        self.assertFalse(os.path.exists(os.path.join(self.project.path, ".git", "coast-eng-standards-gate", "last-push.log")),
                         "nor does it write the push's log")

    def test_own_mode_skips_the_pieces_the_config_switches_off(self):
        self._web_project()
        self._set_config(own_checks={"off": ["types", "tests"], "seconds": 600})
        overrides, record = self._web_stubs()
        code, out = self.project.hook("pre-push", "--own", self._listing("src/one.ts"), env=clean_env(**overrides))
        self.assertEqual(code, 0, out)
        self.assertIn("gate: types OFF (config)", out)
        self.assertIn("gate: tests OFF (config)", out)
        self.assertRegex(out, r"(?m)^gate-time tests 0 skipped$")
        self.assertRegex(out, r"(?m)^gate-time lint \d+ ok$")
        self.assertEqual(len(self._calls(record)), 2, "format and lint only")
        self.assertIn("gate: own checks finished", out)
        self.assertNotIn("own checks green", out)

    def test_own_mode_on_a_swift_package_builds_and_runs_the_dependent_test_targets(self):
        overrides, record = self._stub_tools()
        self.project.adopt()
        self.project.commit("adopt")
        code, out = self.project.hook("pre-push", "--own", self._listing("Sources/App/One.swift"), env=clean_env(**overrides))
        self.assertEqual(code, 0, out)
        for piece in ("format", "lint", "types", "tests"):
            self.assertRegex(out, rf"(?m)^gate-time {piece} \d+ ok$")
        calls = self._calls(record)
        self.assertIn("swift build", calls, "incremental, errors only")
        self.assertIn("swift test --skip-build --filter ^(AppTests)\\.", calls)
        self.assertFalse(any("-warnings-as-errors" in call for call in calls))
        self.assertIn("tests: 3 test(s) ran (swift test)", out)

    def test_own_mode_builds_a_swift_package_and_its_tests_before_the_tests_start(self):
        # Criterion: the time limit counts from gate-tests-start, so all compiling comes before that line.
        overrides, record = self._stub_tools()
        self.project.adopt()
        self.project.commit("adopt")
        code, out = self.project.hook("pre-push", "--own", self._listing("Sources/App/One.swift"),
                                      env=clean_env(**overrides))
        self.assertEqual(code, 0, out)
        calls = [call for call in self._calls(record) if call.startswith(("swift build", "swift test"))]
        self.assertEqual(calls, ["swift build", "swift build --build-tests", "swift test --skip-build --filter ^(AppTests)\\."])
        self.assertEqual(out.count("gate-tests-start\n"), 1, out)
        self.assertLess(out.index("gate-time types"), out.index("gate-tests-start"))

    def test_own_mode_fails_a_swift_package_whose_tests_do_not_compile(self):
        # Criterion: a test build that fails is a failed tests piece with its own error, and no test runs.
        overrides, record = self._stub_tools()
        self.project.adopt()
        self.project.commit("adopt")
        code, out = self.project.hook("pre-push", "--own", self._listing("Sources/App/One.swift"),
                                      env=clean_env(STUB_TEST_BUILD_FAILS="1", **overrides))
        self.assertEqual(code, 1, out)
        self.assertRegex(out, r"(?m)^gate-time tests \d+ failed$")
        self.assertIn("Tests/AppTests/OneTests.swift:1:1: error: stubbed test build error", out)
        self.assertNotIn("gate-tests-start", out)
        self.assertFalse(any(call.startswith("swift test") for call in self._calls(record)))

    def test_own_mode_does_not_pass_a_swift_test_filter_that_ran_nothing(self):
        # Criterion: verify the selected tests actually ran. A filter that matches no test exits 0.
        overrides, _record = self._stub_tools()
        self.project.adopt()
        self.project.commit("adopt")
        for ran, words in (("0", "the selected tests ran nothing"), ("", "how many of the selected tests ran could not be read")):
            code, out = self.project.hook("pre-push", "--own", self._listing("Sources/App/One.swift"),
                                          env=clean_env(STUB_RAN=ran, **overrides))
            self.assertIn(f"gate-no-tests swift test: {words}", out)
            self.assertNotRegex(out, r"(?m)^gate-time tests \d+ ok$")
            self.assertNotIn("test(s) ran", out)

    def test_own_mode_runs_the_whole_package_when_no_target_owns_a_changed_file(self):
        # Criterion: an unknown mapping gets a wider run with a printed reason, never a skip that passes.
        overrides, record = self._stub_tools()
        self.project.adopt()
        self.project.write("Loose/Stray.swift", "import Foundation\nlet stray = 1\n")
        self.project.commit("a file no target owns")
        code, out = self.project.hook("pre-push", "--own", self._listing("Loose/Stray.swift"), env=clean_env(**overrides))
        self.assertEqual(code, 0, out)
        self.assertIn("gate: tests — the whole suite: the package graph gave no test selection "
                      "(Loose/Stray.swift belongs to no target of the package, so everything runs)", out)
        self.assertIn("swift test --skip-build", self._calls(record))
        self.assertRegex(out, r"(?m)^gate-time tests \d+ ok$")
        self.assertNotIn("tests SKIPPED", out)

    def test_own_mode_runs_the_whole_suite_for_a_runner_it_cannot_name_test_files_to(self):
        self._web_project()
        self.project.write("package.json", json.dumps({"name": "site", "scripts": {"test": "mocha"}}))
        overrides, record = self._web_stubs()
        code, out = self.project.hook("pre-push", "--own", self._listing("src/one.ts"), env=clean_env(**overrides))
        self.assertEqual(code, 0, out)
        self.assertIn("gate: tests — the whole suite: the test script (mocha) is not jest or vitest", out)
        self.assertEqual(self._calls(record)[-1], "npm test --silent")
        self.assertRegex(out, r"(?m)^gate-time tests \d+ ok$")
        self.assertNotIn("gate-unjudged", out)

    def test_own_mode_names_tests_it_cannot_run_as_not_judged(self):
        self._web_project()
        self.project.write("package.json", json.dumps({"name": "site", "scripts": {}}))
        overrides, record = self._web_stubs()
        code, out = self.project.hook("pre-push", "--own", self._listing("src/one.ts"), env=clean_env(**overrides))
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"(?m)^gate-unjudged tests package.json has no test script, so the 1 test file\(s\) "
                              r"for this change cannot run; add a test script$")
        self.assertRegex(out, r"(?m)^gate-time tests 0 skipped$")
        self.assertFalse(any("test" in call.split()[1:2] for call in self._calls(record)), "no test command ran")

    def test_own_mode_skips_tests_with_a_proven_reason_when_no_test_file_belongs_to_the_change(self):
        # The documented no-test case: no test file is named for the change, so nothing is left open.
        self._web_project()
        overrides, _ = self._web_stubs()
        code, out = self.project.hook("pre-push", "--own", self._listing("src/two.ts"), env=clean_env(**overrides))
        self.assertEqual(code, 0, out)
        self.assertIn("gate: tests SKIPPED — no test file among the changed files", out)
        self.assertNotIn("gate-unjudged", out)
        self.assertNotIn("gate-no-tests", out)

    def test_an_after_merge_push_leaves_build_and_tests_and_runs_own_checks(self):
        base, tip = self._web_project()
        self._set_config(full_checks={"where": "after-merge"})
        overrides, record = self._web_stubs()
        code, out = self.project.hook("pre-push", "--seat", "build,tests,own-checks", stdin=self._push_refs(base, tip),
                                      env=clean_env(**overrides))
        self.assertEqual(code, 0, out)
        self.assertIn("gate: build — NOT RUN in this push (full_checks.where is after-merge); pending until a full run", out)
        self.assertIn("gate: tests — NOT RUN in this push (full_checks.where is after-merge); pending until a full run", out)
        self.assertIn("gate: PENDING — the build and the tests did not run in this push, and nothing here schedules them.", out)
        self.assertIn("gate: PENDING — before a deploy, on a clean checkout of the default branch: "
                      "python3 .coast-eng-standards/checks/nightly.py verify", out)
        self.assertNotIn("runs after the merge", out, "no later run is promised")
        self.assertRegex(out, r"push-time own-checks [0-9]+ ok")
        self.assertRegex(out, r"push-time total [0-9]+ ok")
        self.assertNotIn("push-time build ", out)
        self.assertNotIn("push-time tests ", out)
        self.assertIn("gate: own-checks (", out)
        self.assertIn("own-checks: configured checks passed on 1 file(s)", out)
        calls = self._calls(record)
        self.assertNotIn("npx --no-install tsc --noEmit", calls, "the build seat's whole type check did not run")
        self.assertIn("npx --no-install vitest run --passWithNoTests tests/one.test.ts", calls,
                      "the test file named after the changed file, not every test that imports it")
        # The same content again: proven, nothing runs.
        before = len(calls)
        code, out = self.project.hook("pre-push", "--seat", "own-checks", stdin=self._push_refs(base, tip), env=clean_env(**overrides))
        self.assertEqual(code, 0, out)
        self.assertIn("own-checks: already proven at finish time (1 file(s))", out)
        self.assertEqual(len(self._calls(record)), before)

    def test_an_after_merge_push_is_refused_when_its_own_checks_fail(self):
        base, tip = self._web_project()
        self._set_config(full_checks={"where": "after-merge"})
        overrides, _ = self._web_stubs()
        code, out = self.project.hook("pre-push", "--seat", "own-checks", stdin=self._push_refs(base, tip),
                                      env=clean_env(STUB_LINT_FAIL="1", **overrides))
        self.assertEqual(code, 1, out)
        self.assertRegex(out, r"push-time own-checks [0-9]+ failed")
        self.assertRegex(out, r"push-time total [0-9]+ failed")
        self.assertIn(":0:lint: the lint piece failed on what this push changed", out)
        self.assertIn("gate: REFUSED. What failed:", out)

    def test_a_push_under_the_default_setting_is_unchanged(self):
        base, tip = self._web_project()
        overrides, record = self._web_stubs()
        code, out = self.project.hook("pre-push", "--seat", "build,own-checks", stdin=self._push_refs(base, tip),
                                      env=clean_env(**overrides))
        self.assertEqual(code, 0, out)
        self.assertIn("gate: typecheck (tsc --noEmit, warnings-as-errors)", out)
        self.assertNotIn("own-checks", out)
        self.assertNotIn("PENDING", out)
        self.assertNotIn("gate-time", out)
        self.assertEqual(self._calls(record), ["npx --no-install tsc --noEmit"])

    def test_full_runs_every_seat_after_a_failure_and_reports_times_and_failed_tests(self):
        self._web_project()
        overrides, record = self._web_stubs()
        code, out = self.project.hook("pre-push", "--full", "--seat", "build,tests,lint,format,rules-scan",
                                      env=clean_env(STUB_LINT_FAIL="1", STUB_TEST_FAIL="1", **overrides))
        self.assertEqual(code, 1, out)
        self.assertIn("gate: scope all", out)
        for seat, result in (("build", "ok"), ("tests", "failed"), ("lint", "failed"), ("format", "ok"),
                             ("rules-scan", "(ok|failed)")):
            self.assertRegex(out, rf"(?m)^gate-time {seat} \d+ {result}$")
            self.assertEqual(len(re.findall(rf"(?m)^gate-time {seat} ", out)), 1, f"one line for {seat}")
        self.assertRegex(out, r"(?m)^gate-failed-test tests/a\.test\.ts$")
        calls = self._calls(record)
        for whole in ("npx --no-install tsc --noEmit", "npm test --silent", "npx --no-install eslint . --max-warnings 0"):
            self.assertIn(whole, calls)
        (formatter,) = [call for call in calls if call.startswith("npx --no-install prettier --check .")]
        self.assertIn("!.coast-eng-standards/**", formatter)
        self.assertIn("!docs/domain-rules.md", formatter)
        self.assertIn("!CLAUDE.md", formatter)
        self.assertNotIn("!AGENTS.md", formatter, "unmanaged project instructions keep their normal formatting")
        self.assertNotIn("!docs/**", formatter)
        self.assertLess(calls.index("npx --no-install eslint . --max-warnings 0"), calls.index("npm test --silent"),
                        "the tests still run last")
        self.assertNotIn("another push", out)
        self.assertFalse(os.path.exists(os.path.join(self.project.path, ".git", "coast-eng-standards-gate", "failed-tests")))

    def test_full_since_a_commit_narrows_lint_and_tests_and_keeps_the_build_whole(self):
        base, _ = self._web_project()
        overrides, record = self._web_stubs()
        retry = self._listing("tests/a.test.ts")
        code, out = self.project.hook("pre-push", "--full", "--since", base, "--retry-tests", retry,
                                      "--seat", "build,tests,lint", env=clean_env(**overrides))
        self.assertEqual(code, 0, out)
        self.assertIn("gate: scope files", out)
        calls = self._calls(record)
        self.assertIn("npx --no-install tsc --noEmit", calls, "the type check stays whole")
        self.assertIn("npx --no-install eslint --max-warnings 0 src/one.ts tests/a.test.ts", calls)
        self.assertIn("npx --no-install vitest related --run --passWithNoTests src/one.ts tests/a.test.ts", calls)
        self.assertFalse(any("src/two.ts" in call for call in calls))
        # A re-run of the same commit: the tests run what failed, everything else reads the whole tree.
        code, out = self.project.hook("pre-push", "--full", "--since", "HEAD", "--retry-tests", retry,
                                      "--seat", "tests,lint", env=clean_env(**overrides))
        self.assertEqual(code, 0, out)
        calls = self._calls(record)
        self.assertEqual(calls[-2:], ["npx --no-install eslint . --max-warnings 0",
                                      "npx --no-install vitest related --run --passWithNoTests tests/a.test.ts"])

    def test_an_empty_selection_cannot_clear_a_previous_test_failure(self):
        base, _ = self._web_project()
        overrides, _ = self._web_stubs()
        env = clean_env(STUB_NO_TESTS="1", **overrides)
        code, out = self.project.hook("pre-push", "--own", self._listing("src/one.ts"), env=env)
        self.assertEqual(code, 0, out)
        self.assertIn("gate-no-tests vitest", out)
        self.assertRegex(out, r"gate-time tests \d+ skipped")
        code, out = self.project.hook("pre-push", "--full", "--since", base, "--seat", "tests", env=env)
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"gate-time tests \d+ skipped")
        code, out = self.project.hook("pre-push", "--full", "--since", "HEAD", "--seat", "tests",
                                      "--retry-tests", self._listing("tests/a.test.ts"), env=env)
        self.assertEqual(code, 1, out)
        self.assertIn("gate-failed-test tests/a.test.ts", out)
        self.assertRegex(out, r"gate-time tests \d+ failed")
        code, out = self.project.hook("pre-push", "--full", "--seat", "tests", env=env)
        self.assertEqual(code, 1, out)
        self.assertIn("no tests ran", out)

    def test_adopt_ci_installs_the_after_merge_template_once_and_keeps_a_changed_one(self):
        code, out = self.project.adopt("--ci")
        self.assertEqual(code, 0, out)
        script = os.path.join(self.project.path, "ci_scripts", "ci_post_clone.sh")
        self.assertIn("installed ci_scripts/ci_post_clone.sh", out)
        self.assertTrue(os.access(script, os.X_OK), "Xcode Cloud runs it only when it is executable")
        self.assertFalse(os.path.exists(os.path.join(self.project.path, ".github", "workflows", "coast-eng-standards-main-check.yml")))
        with open(script, "a", encoding="utf-8") as handle:
            handle.write("# the project's own line\n")
        code, out = self.project.adopt("--ci")
        self.assertIn("kept ci_scripts/ci_post_clone.sh", out)
        with open(script, encoding="utf-8") as handle:
            self.assertIn("the project's own line", handle.read())

    def test_adopt_without_ci_installs_no_workflow(self):
        self.project.adopt()
        self.assertFalse(os.path.exists(os.path.join(self.project.path, "ci_scripts")))

    def test_failures_mode_prints_a_logs_failure_lines(self):
        self.project.adopt()
        log = self._listing("gate: tests", " FAIL  tests/a.test.ts > a name", "ok line", "src/a.ts(1,1): error TS2304: x")
        code, out = self.project.hook("pre-push", "--failures", log)
        self.assertEqual(code, 0, out)
        self.assertEqual(out.splitlines(), [" FAIL  tests/a.test.ts > a name", "src/a.ts(1,1): error TS2304: x"])

    def _stub_tools(self):
        """A `swift` and a `swift-format` on PATH that print STUB_WARNINGS / STUB_FINDINGS distinct
        finding lines and record their arguments; returns (env overrides, the calls file)."""
        stub_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, stub_dir, True)
        record = os.path.join(stub_dir, "calls.txt")
        for name, var, kind in (("swift", "STUB_WARNINGS", "warning: stubbed warning"),
                                ("swift-format", "STUB_FINDINGS", "warning: [Indentation] stubbed finding"),
                                ("swiftlint", "STUB_LINT", "error: Identifier Name Violation: stubbed")):
            with open(os.path.join(stub_dir, name), "w", encoding="utf-8") as handle:
                handle.write("#!/bin/sh\necho \"" + name + " $@\" >> " + json.dumps(record) + "\n"
                             "if [ \"$1\" = package ]; then echo '" + json.dumps(STUB_GRAPH) + "'; exit 0; fi\n"
                             # As the real `swift test` ends: the count of tests that ran (STUB_RAN, empty for no count line).
                             "if [ \"$1\" = test ] && [ -n \"${STUB_RAN-3}\" ]; then echo \"Executed ${STUB_RAN-3} tests, with 0 failures\"; fi\n"
                             "if [ \"$2\" = --build-tests ] && [ -n \"${STUB_TEST_BUILD_FAILS:-}\" ]; then\n"
                             "  echo 'Tests/AppTests/OneTests.swift:1:1: error: stubbed test build error'; exit 1\nfi\n"
                             "i=0\nwhile [ $i -lt ${" + var + ":-0} ]; do\n"
                             "  echo \"Sources/App/One.swift:$((i+1)):5: " + kind + " $i\"\n  i=$((i+1))\ndone\nexit 0\n")
            os.chmod(os.path.join(stub_dir, name), 0o755)
        return {"PATH": stub_dir + os.pathsep + os.environ.get("PATH", "")}, record

    def _baseline_entries(self):
        return {e["id"]: e for e in json.loads(self.project.read(".coast-eng-standards/ratchet-baseline.json"))["baselines"]}

    def test_pre_push_build_seat_is_strict_without_a_baseline_and_a_ratchet_under_one(self):
        overrides, record = self._stub_tools()
        self.project.adopt()
        # No build-warnings entry: the build runs with warnings as errors.
        code, out = self.project.hook("pre-push", "--seat", "build", env=clean_env(STUB_WARNINGS="1", **overrides))
        self.assertEqual(code, 0, out)
        self.assertIn("gate: build (warnings-as-errors)", out)
        with open(record, encoding="utf-8") as handle:
            self.assertIn("-warnings-as-errors", handle.read())
        # Under an entry of 2 the same build is a ratchet: 2 passes, 3 refuses in the ratchet's own line.
        baseline = json.loads(self.project.read(".coast-eng-standards/ratchet-baseline.json"))
        baseline["baselines"].append({"id": "build-warnings", "count": 2, "deadline": "2099-12-03",
                                      "written": "2099-09-04", "by": "Tester", "moves": []})
        self.project.write(".coast-eng-standards/ratchet-baseline.json", json.dumps(baseline))
        os.remove(record)
        code, out = self.project.hook("pre-push", "--seat", "build", env=clean_env(STUB_WARNINGS="2", **overrides))
        self.assertEqual(code, 0, out)
        self.assertIn("gate: build (warnings ratchet", out)
        self.assertIn("OK ratchet build-warnings: 2 reported, equal to the baseline", out)
        with open(record, encoding="utf-8") as handle:
            self.assertIn("swift package describe", handle.read(), "a ratcheted build recompiles the package's own targets")
        with open(record, encoding="utf-8") as handle:
            self.assertNotIn("-warnings-as-errors", handle.read())
        code, out = self.project.hook("pre-push", "--seat", "build", env=clean_env(STUB_WARNINGS="3", **overrides))
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL ratchet .coast-eng-standards/ratchet-baseline.json:0:build-warnings:", out)
        self.assertIn("[C-4]", out)
        self.assertIn("the push was refused", out)
        # A FALL passes: a build prints warnings only for what it recompiles, so a smaller
        # number is an improvement or a warm build — never a reason to refuse a push.
        code, out = self.project.hook("pre-push", "--seat", "build", env=clean_env(STUB_WARNINGS="0", **overrides))
        self.assertEqual(code, 0, out)
        self.assertIn("below the baseline of 2", out)
        self.assertIn("lower the baseline", out)

    def test_adopt_measure_tools_writes_the_tool_baselines_from_what_the_tools_report(self):
        overrides, _ = self._stub_tools()
        with unittest.mock.patch.dict(os.environ, dict(overrides, STUB_WARNINGS="2", STUB_FINDINGS="3", STUB_LINT="4")):
            code, out = self.project.adopt("--measure-tools")
        self.assertEqual(code, 0, out)
        entries = self._baseline_entries()
        self.assertEqual((entries["build-warnings"]["count"], entries["build-warnings"]["deadline"]), (2, "2099-12-03"))
        self.assertEqual(entries["format-findings"]["count"], 3)
        self.assertEqual(entries["lint-findings"]["count"], 4)
        self.assertIn("build-warnings measured 2", out)
        # The per-file map travels with each count (E8): a scoped push is judged against it.
        self.assertEqual(entries["build-warnings"]["files"], {"Sources/App/One.swift": 2})
        self.assertEqual(entries["lint-findings"]["files"], {"Sources/App/One.swift": 4})
        # Under its entry the lint seat counts instead of running strict; one more finding refuses.
        code, out = self.project.hook("pre-push", "--seat", "lint", env=clean_env(STUB_LINT="4", **overrides))
        self.assertEqual(code, 0, out)
        self.assertIn("gate: lint (findings ratchet", out)
        code, out = self.project.hook("pre-push", "--seat", "lint", env=clean_env(STUB_LINT="5", **overrides))
        self.assertEqual(code, 1, out)
        self.assertIn(":lint-findings:", out)
        # A re-measure that fell lowers the count; one that rose is not raised.
        with unittest.mock.patch.dict(os.environ, dict(overrides, STUB_WARNINGS="0", STUB_FINDINGS="5", STUB_LINT="4")):
            code, out = self.project.adopt("--measure-tools")
        self.assertEqual(code, 0, out)
        entries = self._baseline_entries()
        self.assertEqual(entries["build-warnings"]["count"], 0)
        self.assertEqual(entries["build-warnings"]["files"], {}, "the map follows a lowered count")
        self.assertEqual(entries["format-findings"]["count"], 3)
        self.assertEqual(entries["format-findings"]["files"], {"Sources/App/One.swift": 3}, "a rise leaves the map with its count")
        self.assertIn("format-findings is 5 in the tree, above its baseline of 3", out)
        # A clean project writes no tool entry at all: its seats stay strict.
        fresh = Project()
        self.addCleanup(fresh.cleanup)
        with unittest.mock.patch.dict(os.environ, dict(overrides, STUB_WARNINGS="0", STUB_FINDINGS="0", STUB_LINT="0")):
            code, out = fresh.adopt("--measure-tools")
        self.assertEqual(code, 0, out)
        ids = {e["id"] for e in json.loads(fresh.read(".coast-eng-standards/ratchet-baseline.json"))["baselines"]}
        self.assertNotIn("build-warnings", ids)
        self.assertNotIn("format-findings", ids)
        self.assertIn("the seat stays strict", out)

    def test_pre_commit_holds_doc_comments_on_added_lines_only(self):
        self.project.adopt()
        self.project.write("Sources/App/Api.swift", "import Foundation\npublic struct Api {\n    public func go() {}\n}\n")
        sh(self.project.path, "git", "add", "-A")
        code, out = self.project.hook("pre-commit")
        self.assertEqual(code, 1, out)
        self.assertIn(":doc-comments:", out)
        self.assertIn("[DOC-1]", out)
        self.assertNotIn("doc-comments (staged)", out, "the whole-file seat is gone; the staged scan holds added lines")

    def test_a_project_with_its_own_hooks_keeps_them(self):
        # one adopting web project had scripts/git-hooks/pre-push running gitleaks; adopting pointed
        # core.hooksPath at .githooks and switched it off without a word.
        self.project.write("scripts/git-hooks/pre-push", "#!/bin/sh\necho 'the project own pre-push ran'\nexit 0\n")
        self.project.write("scripts/git-hooks/pre-commit", "#!/bin/sh\necho 'the project own pre-commit ran'\nexit 0\n")
        os.chmod(os.path.join(self.project.path, "scripts/git-hooks/pre-push"), 0o755)
        os.chmod(os.path.join(self.project.path, "scripts/git-hooks/pre-commit"), 0o755)
        self.project.write("package.json", json.dumps({"scripts": {"prepare": "git config core.hooksPath scripts/git-hooks"}}))
        self.project.commit("its own hooks")
        sh(self.project.path, "git", "config", "core.hooksPath", "scripts/git-hooks")
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.project.read(".coast-eng-standards/previous-hooks-path").strip(), "scripts/git-hooks")
        self.assertIn("they are kept and run after ours", out)
        self.assertIn('its "prepare" script sets core.hooksPath back', out, "the script that would undo this is named")
        code, out = self.project.hook("pre-commit")
        self.assertEqual(code, 0, out)
        self.assertIn("the project own pre-commit ran", out)
        code, out = self.project.hook("pre-push", "--seat", "rules-scan")
        self.assertNotIn("the project own pre-push ran", out, "a named seat is not a whole push")

    def test_a_founder_can_excuse_one_seat_with_a_date_and_an_agent_cannot(self):
        # A wrong check would otherwise block every push: the rules forbid --no-verify, so an
        # agent that finds a false positive can only stop. The door is dated and recorded.
        self.project.adopt()
        today = _dt.date.today()
        def exceptions(entry):
            self.project.write(".coast-eng-standards/rules-exceptions.json", json.dumps({"exceptions": [entry]}))
        exceptions({"seat": "rules-scan", "reason": "the check misreads our path alias",
                    "who": "Pat Lee", "when": str(today), "until": str(today + _dt.timedelta(days=14))})
        code, out = self.project.hook("pre-push", "--seat", "rules-scan")
        self.assertEqual(code, 0, out)
        self.assertIn("rules-scan SKIPPED", out)
        self.assertIn("excused by Pat Lee", out)
        self.assertIn("the check misreads our path alias", out)
        # Expired: the seat runs again and says so.
        exceptions({"seat": "rules-scan", "reason": "stale", "who": "Pat Lee",
                    "when": "2026-01-01", "until": str(today - _dt.timedelta(days=1))})
        code, out = self.project.hook("pre-push", "--seat", "rules-scan")
        self.assertIn("the exception expired", out)
        self.assertIn("gate: rules-scan (tree + ratchets)", out)
        # No date at all is not a door.
        exceptions({"seat": "rules-scan", "reason": "forever please", "who": "an agent"})
        code, out = self.project.hook("pre-push", "--seat", "rules-scan")
        self.assertIn("names no 'until' date", out)
        self.assertIn("gate: rules-scan (tree + ratchets)", out)
        # The file is GOVERNING, so the session hook refuses an agent editing it.
        os.remove(os.path.join(self.project.path, ".coast-eng-standards/rules-exceptions.json"))

    def test_dry_run_writes_nothing(self):
        before = self.project.snapshot()
        code, out = self.project.adopt("--dry-run")
        self.assertEqual(code, 0, out)
        self.assertIn("would write", out)
        self.assertEqual(self.project.snapshot(), before)

    def test_founder_text_outside_the_claude_block_survives(self):
        self.project.write("CLAUDE.md", "# My app\n\nMy own notes stay.\n")
        self.project.adopt()
        text = self.project.read("CLAUDE.md")
        self.assertIn("My own notes stay.", text)
        self.assertEqual(text.count("coast-standards: begin"), 1)
        self.project.adopt()
        self.assertEqual(self.project.read("CLAUDE.md"), text)

    def test_a_block_under_the_old_markers_is_replaced_not_doubled(self):
        self.project.write("CLAUDE.md", "# My app\n\nMy own notes stay.\n\n"
                           "<!-- up-coast-standards: begin (old) -->\nold block\n<!-- up-coast-standards: end -->\n")
        self.project.adopt()
        text = self.project.read("CLAUDE.md")
        self.assertIn("My own notes stay.", text)
        self.assertNotIn("old block", text)
        self.assertNotIn("up-coast-standards", text)
        self.assertEqual(text.count("<!-- coast-standards: begin"), 1)
        self.assertEqual(text.count("<!-- coast-standards: end -->"), 1)

    def test_claude_md_markers_in_a_wrong_arrangement_refuse_before_anything_is_written(self):
        # The old rewrite appended a block on every run when the end marker came first, and after
        # an orphaned begin the next run deleted the builder's text up to the appended block.
        # Any arrangement but one begin followed by one end (or none) is refused, and nothing is written.
        wrong = {
            "end before begin": "# My app\n\n<!-- coast-standards: end -->\nMy notes.\n<!-- coast-standards: begin (x) -->\n",
            "orphaned begin": "# My app\n\n<!-- coast-standards: begin (x) -->\nMy notes after it.\n",
            "two blocks": "# My app\n\n<!-- up-coast-standards: begin (old) -->\nold\n<!-- up-coast-standards: end -->\n"
                          "<!-- coast-standards: begin (x) -->\nnew\n<!-- coast-standards: end -->\n",
        }
        for name, text in wrong.items():
            with self.subTest(name):
                self.project.write("CLAUDE.md", text)
                before = self.project.snapshot()
                with self.assertRaises(SystemExit) as caught:
                    self.project.adopt()
                self.assertIn("CLAUDE.md", str(caught.exception))
                self.assertIn("nothing was written", str(caught.exception))
                self.assertEqual(self.project.snapshot(), before, name)
        # A stray comment elsewhere is not a marker; the one true pair is found and replaced in place.
        self.project.write("CLAUDE.md", "# My app\n\nBefore.\n<!-- coast-standards: begin (x) -->\nstale\n<!-- coast-standards: end -->\nAfter.\n")
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        text = self.project.read("CLAUDE.md")
        self.assertNotIn("stale", text)
        self.assertLess(text.index("Before."), text.index("<!-- coast-standards: begin"))
        self.assertLess(text.index("<!-- coast-standards: end -->"), text.index("After."))

    def test_our_own_hooks_dir_under_another_spelling_is_never_kept_as_previous_hooks(self):
        # 1.17.1: a project whose core.hooksPath named our hooks dir by its absolute path was
        # re-adopted with its own pre-push recorded as the "previous" hooks, so the push to main
        # would have run the gate twice, the second time from inside the first.
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        sh(self.project.path, "git", "config", "core.hooksPath", os.path.join(self.project.path, ".githooks"))
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        self.assertFalse(os.path.exists(os.path.join(self.project.path, ".coast-eng-standards/previous-hooks-path")), out)
        self.assertNotIn("kept and run after ours", out)
        # A record an earlier adopt left behind is removed.
        self.project.write(".coast-eng-standards/previous-hooks-path", ".githooks\n")
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        self.assertFalse(os.path.exists(os.path.join(self.project.path, ".coast-eng-standards/previous-hooks-path")), out)
        self.assertIn("a pre-push must not run itself after itself", out)

    def test_hooks_in_gits_own_hooks_dir_are_kept_and_an_executable_one_runs_as_itself(self):
        # pre-commit-framework, lefthook and the old husky install into .git/hooks with no
        # core.hooksPath; pointing it at .githooks switched them off. And a hook whose shebang
        # says python breaks when forced through sh — an executable one runs as itself.
        hooks = sh(self.project.path, "git", "rev-parse", "--git-path", "hooks")
        self.project.write(os.path.join(hooks, "pre-commit"),
                           "#!/usr/bin/env python3\nprint('the python pre-commit ran'); raise SystemExit(0)\n")
        os.chmod(os.path.join(self.project.path, hooks, "pre-commit"), 0o755)
        self.project.write(os.path.join(hooks, "commit-msg"), "#!/bin/sh\necho 'the plain commit-msg ran'\nexit 0\n")  # not executable: sh runs it
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.project.read(".coast-eng-standards/previous-hooks-path").strip(), hooks)
        self.assertIn("they are kept and run after ours", out)
        code, out = self.project.hook("pre-commit")
        self.assertEqual(code, 0, out)
        self.assertIn("the python pre-commit ran", out)
        message = os.path.join(self.project.path, "MSG")
        with open(message, "w") as handle:
            handle.write("Fix the row\n")
        code, out = self.project.hook("commit-msg", message)
        self.assertEqual(code, 0, out)
        self.assertIn("the plain commit-msg ran", out)

    def test_a_governed_file_the_new_release_no_longer_ships_is_removed(self):
        # A module renamed upstream left its old file in .coast-eng-standards/checks for ever. The manifest
        # says what was installed; what this release does not ship is removed. A file the
        # builder put there is not the installer's and stays.
        with tempfile.TemporaryDirectory() as older:
            shipped = os.path.join(older, "checks")
            shutil.copytree(CHECKS_DIR, shipped, ignore=shutil.ignore_patterns("__pycache__", "tests"))
            with open(os.path.join(shipped, "old_module.py"), "w") as handle:
                handle.write("# renamed upstream after this release\n")
            with unittest.mock.patch.object(adopt, "CHECKS_DIR", shipped):
                code, out = self.project.adopt()
            self.assertEqual(code, 0, out)
        self.assertTrue(os.path.isfile(os.path.join(self.project.path, ".coast-eng-standards/checks/old_module.py")))
        manifest = json.loads(self.project.read(".coast-eng-standards/installed.json"))
        self.assertIn(".coast-eng-standards/checks/old_module.py", manifest["files"])
        self.assertIn(".githooks/pre-push", manifest["files"])
        self.project.write(".coast-eng-standards/checks/mine.py", "# the builder's own\n")
        code, out = self.project.adopt("--dry-run")
        self.assertIn("would remove", out)
        self.assertTrue(os.path.isfile(os.path.join(self.project.path, ".coast-eng-standards/checks/old_module.py")))
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        self.assertIn("removed", out)
        self.assertIn(".coast-eng-standards/checks/old_module.py", out)
        self.assertFalse(os.path.isfile(os.path.join(self.project.path, ".coast-eng-standards/checks/old_module.py")))
        self.assertTrue(os.path.isfile(os.path.join(self.project.path, ".coast-eng-standards/checks/mine.py")))
        self.assertNotIn(".coast-eng-standards/checks/old_module.py", json.loads(self.project.read(".coast-eng-standards/installed.json"))["files"])

    def test_detect_platform_reads_the_pbxproj_of_an_xcodeproj_only_project(self):
        # Every one of the builder's apps is an .xcodeproj with no Package.swift; detection returned None for all of them.
        def pbxproj(*settings):
            folder = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, folder, True)
            os.makedirs(os.path.join(folder, "App.xcodeproj"))
            with open(os.path.join(folder, "App.xcodeproj", "project.pbxproj"), "w") as handle:
                handle.write("// !$*UTF8*$!\n{\n\tbuildSettings = {\n" + "".join(f"\t\t{line};\n" for line in settings) + "\t};\n}\n")
            return folder
        self.assertEqual(adopt.detect_platform(pbxproj("SDKROOT = iphoneos", "SWIFT_VERSION = 5.0")), "ios")
        self.assertEqual(adopt.detect_platform(pbxproj("SDKROOT = macosx")), "macos")
        self.assertEqual(adopt.detect_platform(pbxproj('SUPPORTED_PLATFORMS = "iphoneos iphonesimulator"', "SDKROOT = auto")), "ios")
        self.assertIsNone(adopt.detect_platform(pbxproj('SUPPORTED_PLATFORMS = "iphoneos iphonesimulator macosx"')), "both platforms: ask")
        self.assertIsNone(adopt.detect_platform(pbxproj("SWIFT_VERSION = 5.0")), "no SDK named: ask")

    def test_founder_edited_seed_survives_a_re_adopt(self):
        """A shipped lint seed the builder edited is kept; one still equal to the old shipped seed takes the new one."""
        with tempfile.TemporaryDirectory() as fake_standards:
            lint = os.path.join(fake_standards, "enforcement", "lint")
            os.makedirs(lint)
            shutil.copytree(os.path.join(REPO_ROOT, "rules"), os.path.join(fake_standards, "rules"))
            with open(os.path.join(lint, "swiftlint.yml"), "w") as handle:
                handle.write("opt_in_rules:\n  - force_unwrapping\n")
            with open(os.path.join(lint, "swift-format.json"), "w") as handle:
                handle.write('{"version": 1}\n')
            original_root = adopt.STANDARDS_ROOT
            adopt.STANDARDS_ROOT = fake_standards
            try:
                code, out = self.project.adopt()
                self.assertEqual(code, 0, out)
                self.assertIn("wrote                  .swiftlint.yml", out)
                self.assertEqual(self.project.read(".swiftlint.yml"), "opt_in_rules:\n  - force_unwrapping\n")
                # The builder edits one seed; the other stays as shipped. Then the shipped seeds change.
                self.project.write(".swiftlint.yml", "opt_in_rules:\n  - force_unwrapping\n  - my_own_rule\n")
                with open(os.path.join(lint, "swiftlint.yml"), "w") as handle:
                    handle.write("opt_in_rules:\n  - force_unwrapping\n  - force_try\n")
                with open(os.path.join(lint, "swift-format.json"), "w") as handle:
                    handle.write('{"version": 2}\n')
                code, out = self.project.adopt()
                self.assertEqual(code, 0, out)
                self.assertIn("kept (builder-edited)  .swiftlint.yml", out)
                self.assertEqual(self.project.read(".swiftlint.yml"), "opt_in_rules:\n  - force_unwrapping\n  - my_own_rule\n")
                self.assertIn("replaced               .swift-format", out)
                self.assertEqual(self.project.read(".swift-format"), '{"version": 2}\n')
                # The rules document is a seed that is never replaced, edited or not.
                self.project.write("docs/domain-rules.md", "# mine\n")
                self.project.adopt()
                self.assertEqual(self.project.read("docs/domain-rules.md"), "# mine\n")
            finally:
                adopt.STANDARDS_ROOT = original_root

    def test_first_adoption_secret_scan_reports_a_planted_secret(self):
        self.project.write("Sources/App/Keys.swift", 'let apiKey = "sk-ant-api03-abcdefghijklmnopqrstuvwxyz0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"\n')
        self.project.commit("plant")
        code, out = self.project.adopt()
        self.assertEqual(code, 1, out)
        self.assertIn("secret-literal", out)
        self.assertIn("Sources/App/Keys.swift", out)


    def test_writing_guides_install_as_editable_skills_and_can_be_switched_off(self):
        developer = ".claude/skills/write-developer-documentation/SKILL.md"
        guide = ".claude/skills/write-a-guide/SKILL.md"
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        with open(os.path.join(REPO_ROOT, "skills", "write-developer-documentation", "SKILL.md"), encoding="utf-8") as handle:
            self.assertEqual(self.project.read(developer), handle.read())
        self.assertTrue(os.path.isfile(os.path.join(self.project.path, guide)))
        for skill in (developer, guide):
            self.assertNotRegex(self.project.read(skill), r"(?i)\b(?:opus|sonnet)\b|the model you are running on")
        block = self.project.read("CLAUDE.md")
        self.assertIn("follow the writing guides in `.claude/skills/write-developer-documentation/SKILL.md`", block)
        self.assertIn("They are guidance, not checks", block)
        # An edited guide is the builder's: a re-adopt keeps it, and so does switching it off.
        self.project.write(guide, self.project.read(guide) + "\nOur own house rule.\n")
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        self.assertIn("Our own house rule.", self.project.read(guide))
        self.project.write(".coast-eng-standards/config.json", json.dumps(dict(json.loads(self.project.read(".coast-eng-standards/config.json")),
                                                             writing_guides={"off": ["write-developer-documentation", "write-a-guide"]})))
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        self.assertFalse(os.path.exists(os.path.join(self.project.path, developer)), "an unedited guide switched off is removed")
        self.assertFalse(os.path.exists(os.path.dirname(os.path.join(self.project.path, developer))))
        self.assertIn("Our own house rule.", self.project.read(guide), "an edited guide switched off is kept")
        self.assertIn("OFF in the config, but edited here", out)
        block = self.project.read("CLAUDE.md")
        self.assertIn("uses its own documentation instructions", block)
        self.assertNotIn("write-developer-documentation", block)
        # Switched back on, the removed guide returns.
        self.project.write(".coast-eng-standards/config.json", json.dumps(dict(json.loads(self.project.read(".coast-eng-standards/config.json")),
                                                             writing_guides={"off": []})))
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        self.assertTrue(os.path.isfile(os.path.join(self.project.path, developer)))

    def test_the_rules_document_upgrades_by_release_stamp(self):
        rules = "docs/domain-rules.md"
        shipped = shipped_ios_rules()
        body = shipped.split("\n", 1)[1]
        self.assertTrue(shipped.startswith("<!-- coast-standards-release: "), "the shipped file carries a release stamp")
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.project.read(rules), shipped)
        # An old number stamp with the same text: replaced, no backup kept.
        self.project.write(rules, "<!-- coast-rules-version: 8 -->\n" + body)
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.project.read(rules), shipped)
        self.assertIn("no backup was kept", out)
        self.assertFalse(os.path.exists(os.path.join(self.project.path, "docs", "domain-rules.v8.md")))
        # An old stamp with the builder's edits: replaced, and the edited copy kept beside it.
        self.project.write(rules, "<!-- coast-rules-version: 8 -->\n" + body + "\n- **MINE-1** Our own rule. [check: review]\n")
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.project.read(rules), shipped)
        self.assertIn("MINE-1", self.project.read("docs/domain-rules.v8.md"))
        # The same release, edited: the builder's file, left alone.
        edited = shipped + "\n- **MINE-2** Another rule. [check: review]\n"
        self.project.write(rules, edited)
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.project.read(rules), edited)
        self.assertIn("kept (builder-edited)  docs/domain-rules.md", out)
        # No stamp at all: a file the builder wrote themselves is never replaced.
        self.project.write(rules, "# Our rules\n")
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.project.read(rules), "# Our rules\n")

    def test_an_unstamped_rules_document_the_installer_wrote_is_upgraded(self):
        rules = "docs/domain-rules.md"
        shipped = shipped_ios_rules()
        old = "# Project rules\n\nAn older unstamped copy.\n"
        self.project.write(rules, old)
        seeds_path = ".coast-eng-standards/seeds.json"
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.project.read(rules), old, "a file the installer did not write is kept")
        seeds = json.loads(self.project.read(seeds_path))
        seeds[rules] = {"sha256": hashlib.sha256(old.encode("utf-8")).hexdigest(), "written": "2026-09-01"}
        self.project.write(seeds_path, json.dumps(seeds))
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.project.read(rules), shipped, "an unedited copy the installer wrote is upgraded")

    def test_lower_baselines_writes_only_the_baselines_and_only_downwards(self):
        # A push refused for a count that FELL is answered by the agent, not by a hand edit to a
        # governing file: the switch measures the tree with the project's own installed scanner,
        # lowers what fell, never raises, and installs nothing else.
        self.project.write("Sources/App/Two.swift", "import Foundation\nlet two = 2 // why two\nlet three = 3 // why three\n")
        self.project.commit("two trailing comments")
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        self.assertEqual(self._baseline_entries()["inline-comment"]["count"], 2)
        self.project.write("Sources/App/Two.swift", "import Foundation\nlet two = 2\nlet three = 3 // why three\n")
        self.project.commit("one comment gone")
        code, out = self.project.scan("--tree")
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL ratchet inline-comment: 1 in the tree, below the baseline of 2", out)
        self.assertIn("run adopt.py <project> --lower-baselines", out)
        before = self.project.snapshot()
        code, out = self.project.adopt("--lower-baselines")
        self.assertEqual(code, 0, out)
        self.assertIn("inline-comment fell 2 → 1; lowered (its deadline 2099-12-03 stays)", out)
        self.assertIn("Only the baselines were written", out)
        after = self.project.snapshot()
        changed = {path for path in set(before) | set(after) if before.get(path) != after.get(path)}
        self.assertEqual(changed, {".coast-eng-standards/ratchet-baseline.json"}, "nothing but the fallen baseline moved")
        entry = self._baseline_entries()["inline-comment"]
        self.assertEqual((entry["count"], entry["deadline"]), (1, "2099-12-03"))
        code, out = self.project.scan("--tree")
        self.assertEqual(code, 0, out)
        # A rise is reported and left where it was: the switch can only tighten.
        self.project.write("Sources/App/Two.swift", "import Foundation\nlet two = 2 // a\nlet three = 3 // b\nlet four = 4 // c\n")
        self.project.commit("three comments")
        code, out = self.project.adopt("--lower-baselines")
        self.assertEqual(code, 0, out)
        self.assertIn("inline-comment is 3 in the tree, above its baseline of 1 — NOT raised", out)
        self.assertEqual(self._baseline_entries()["inline-comment"]["count"], 1)
        # It takes no other switch, and a project that never adopted is told to adopt first.
        code, out = self.project.adopt("--lower-baselines", "--measure-tools")
        self.assertEqual(code, 2, out)
        self.assertIn("takes no other switch", out)
        fresh = Project()
        self.addCleanup(fresh.cleanup)
        code, out = fresh.adopt("--lower-baselines")
        self.assertEqual(code, 2, out)
        self.assertIn("adopt first", out)


class HookTests(unittest.TestCase):
    """One adopted project for the class (an adoption is seconds of scanning); each test leaves the tree as it found it."""

    @classmethod
    def setUpClass(cls):
        cls.project = Project()
        code, out = cls.project.adopt()
        if code != 0:
            raise AssertionError(out)

    @classmethod
    def tearDownClass(cls):
        cls.project.cleanup()

    def tearDown(self):
        # Unstage first: a test's `git add -A` stages the (untracked) adoption files, and a
        # `reset --hard` would delete them with the staging — found on CI, where no jscpd
        # meant no re-adoption to put them back.
        sh(self.project.path, "git", "reset", "-q")
        sh(self.project.path, "git", "checkout", "-q", "--", ".")
        sh(self.project.path, "git", "clean", "-qfd", "--exclude=.coast-eng-standards", "--exclude=.githooks",
           "--exclude=CLAUDE.md", "--exclude=docs")

    def test_pre_commit_refuses_a_staged_ui_string_literal_and_passes_a_clean_file(self):
        # The finish-time check is off here: it needs swift-format and swiftlint, which a Linux runner lacks.
        config = json.loads(self.project.read(".coast-eng-standards/config.json"))
        config.setdefault("seats", {})["off"] = ["own-checks"]
        self.project.write(".coast-eng-standards/config.json", json.dumps(config))
        self.project.write("Sources/App/Views/HomeView.swift", PLANTED_VIEW)
        sh(self.project.path, "git", "add", "-A")
        code, out = self.project.hook("pre-commit")
        self.assertEqual(code, 1, out)
        self.assertIn("gate: rules-scan (staged)", out)
        self.assertIn(":ui-string-literal:", out)
        self.assertIn("Sources/App/Views/HomeView.swift", out)

        self.project.write("Sources/App/Views/HomeView.swift", CLEAN_VIEW.replace("Copy.title", "Copy.home"))
        sh(self.project.path, "git", "add", "-A")
        code, out = self.project.hook("pre-commit")
        self.assertEqual(code, 0, out)
        self.assertIn("own-checks OFF (config)", out)
        self.assertIn("gate: pre-commit finished", out)
        self.assertNotIn("green", out)
        self.assertFalse(os.path.isdir(os.path.join(self.project.path, ".coast-eng-standards", "checks", "__pycache__")), "the hook must leave no __pycache__ in the project")

    def test_staged_empty_selection_never_reports_a_green_check(self):
        # Criterion: an excluded test file stays unverified in the final hook output.
        project = Project()
        self.addCleanup(project.cleanup)
        code, out = project.adopt()
        self.assertEqual(code, 0, out)
        project.commit("adopt")
        project.write("Sources/App/Views/HomeView.swift", CLEAN_VIEW.replace("Copy.title", "Copy.home"))
        sh(project.path, "git", "add", "-A")
        project.write("empty.sh", "echo 'gate-no-tests vitest selected no tests.'\necho 'gate-time tests 1 skipped'\n")
        code, out = project.hook("pre-commit", env=clean_env(COAST_STANDARDS_OWN_COMMAND="sh empty.sh"))
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL pre-commit own-checks:0:not-judged: no selected tests ran", out)
        self.assertIn("own_checks.py --staged", out)
        self.assertIn("the commit was refused", out)
        self.assertNotIn("green", out)
        self.assertNotIn("gate: pre-commit finished", out)
        # Recovery: once the checks reach a verdict, the same commit goes through.
        project.write("whole.sh", "for piece in format lint types tests; do echo \"gate-time $piece 0 ok\"; done\n")
        code, out = project.hook("pre-commit", env=clean_env(COAST_STANDARDS_OWN_COMMAND="sh whole.sh"))
        self.assertEqual(code, 0, out)
        self.assertIn("gate: pre-commit finished", out)

    def commit_msg(self, text, agent=False):
        path = os.path.join(self.project.path, "MSG")
        with open(path, "w") as handle:
            handle.write(text)
        return self.project.hook("commit-msg", path, env=clean_env(CLAUDECODE="1" if agent else None))

    def test_commit_msg_refuses_an_empty_subject(self):
        code, out = self.commit_msg("\n\n# a comment only\n")
        self.assertEqual(code, 1, out)
        self.assertIn(":empty-subject:", out)

    def test_commit_msg_counts_characters_not_bytes(self):
        # wc -m counts bytes under a C locale: a 98-character subject with two em dashes read as 102.
        subject = "A wrong check is a builder's call — not a dead end — one seat excused, dated, recorded"
        self.assertLessEqual(len(subject), 100)
        path = os.path.join(self.project.path, "MSG")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(subject + "\n")
        code, out = self.project.hook("commit-msg", path, env=clean_env(LC_ALL="C", LANG="C"))
        self.assertEqual(code, 0, out)

    def test_commit_msg_refuses_a_long_subject_and_passes_a_plain_one(self):
        code, out = self.commit_msg("x" * 101 + "\n")
        self.assertEqual(code, 1, out)
        self.assertIn(":subject-length:", out)
        code, out = self.commit_msg("Fix the settings row's missing label\n")
        self.assertEqual(code, 0, out)
        # No trailer is asked of anyone, an agent session included.
        code, out = self.commit_msg("Fix the settings row's missing label\n", agent=True)
        self.assertEqual(code, 0, out)

    def test_commit_msg_keeps_an_issue_number_subject_and_accepts_gits_own_messages(self):
        # `#123 …` is a subject naming an issue, not a git comment (those are `#` alone or `# …`).
        code, out = self.commit_msg("#123 fix the crash on launch\n")
        self.assertEqual(code, 0, out)
        code, out = self.commit_msg("# On branch main\n#\n# Changes to be committed:\n")
        self.assertEqual(code, 1, out)
        self.assertIn(":empty-subject:", out)
        # git's own merge and revert messages may run long; they are git's words.
        long_branch = "feature/" + "x" * 90
        for text in (f"Merge branch '{long_branch}'\n",
                     "Merge remote-tracking branch 'origin/main' into feature\n",
                     "Merge pull request #12 from someone/feature\n",
                     'Revert "Add the row"\n\nThis reverts commit 4b19181c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c.\n'):
            code, out = self.commit_msg(text, agent=True)
            self.assertEqual(code, 0, text + out)
        # A hand-written message that only starts like one is not git's: its subject length counts.
        code, out = self.commit_msg('Revert "' + "x" * 100 + '"\n\nbecause it broke the build\n')
        self.assertEqual(code, 1, out)
        self.assertIn(":subject-length:", out)

    def test_pre_push_scans_the_pushed_sha_from_stdin_not_head(self):
        # `git push origin feature` from main: the ref line names feature's sha, and that is what
        # is scanned — HEAD (main) is clean here, feature carries the literal.
        start = sh(self.project.path, "git", "rev-parse", "HEAD")
        self.addCleanup(sh, self.project.path, "git", "reset", "-q", start)   # the adoption files go back to untracked
        sh(self.project.path, "git", "remote", "add", "origin", self.project.path)
        sh(self.project.path, "git", "update-ref", "refs/remotes/origin/main", "HEAD")
        sh(self.project.path, "git", "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
        sh(self.project.path, "git", "branch", "-q", "--set-upstream-to=origin/main")
        self.addCleanup(sh, self.project.path, "git", "remote", "remove", "origin")
        self.addCleanup(sh, self.project.path, "git", "branch", "-q", "-D", "feature")
        self.project.commit("adopt")
        sh(self.project.path, "git", "update-ref", "refs/remotes/origin/main", "HEAD")
        base = sh(self.project.path, "git", "rev-parse", "HEAD")
        sh(self.project.path, "git", "checkout", "-q", "-b", "feature")
        self.project.write("Sources/App/Views/FeatureView.swift", PLANTED_VIEW.replace("HomeView", "FeatureView"))
        self.project.commit("on the branch")
        tip = sh(self.project.path, "git", "rev-parse", "HEAD")
        sh(self.project.path, "git", "checkout", "-q", "main")
        zero = "0" * 40
        # Pushing feature onto main (`git push origin feature:main`) refuses, though HEAD is main
        # and clean: the pushed sha is feature's. (A push of feature to its own branch runs no
        # check at all since 1.17.0.)
        code, out = self.project.hook("pre-push", "--seat", "rules-scan", stdin=f"refs/heads/feature {tip} refs/heads/main {zero}\n")
        self.assertEqual(code, 1, out)
        self.assertIn("FeatureView.swift", out)
        self.assertIn(f"on {tip[:7]}", out)
        # Pushing main passes: nothing new on it.
        code, out = self.project.hook("pre-push", "--seat", "rules-scan", stdin=f"refs/heads/main {base} refs/heads/main {base}\n")
        self.assertEqual(code, 0, out)
        self.assertNotIn("FeatureView.swift", out)

    def test_pre_push_jscpd_seat_refuses_a_copied_block(self):
        jscpd = find_jscpd()
        if jscpd is None:
            self.fail("jscpd is not installed; the pre-push seat cannot be proven — npm install -g jscpd@5.1.2, or set JSCPD_BIN")
        env = clean_env(JSCPD_BIN=jscpd)
        # Criterion DRY-5: there is no clone baseline; the seat passes on the clean tree.
        code, out = self.project.adopt("--jscpd-bin", jscpd)
        self.assertEqual(code, 0, out)
        self.assertFalse(os.path.exists(os.path.join(self.project.path, ".coast-eng-standards/jscpd-baseline.json")))
        code, out = self.project.hook("pre-push", "--seat", "jscpd", env=env)
        self.assertEqual(code, 0, out)
        self.assertIn("gate: jscpd (no duplicated code)", out)
        # Duplication in test code is not counted (the builder's decision): a copied test block passes.
        test_body = "import XCTest\nfunc check(input: Int) -> Int {\n    var total = 0\n" + BLOCK + "    return total\n}\n"
        self.project.write("Tests/AppTests/OneTests.swift", test_body)
        self.project.write("Tests/AppTests/TwoTests.swift", test_body.replace("check(", "checkAgain("))
        code, out = self.project.hook("pre-push", "--seat", "jscpd", env=env)
        self.assertEqual(code, 0, out)
        # Nor is a copy in a plans folder or a design hand-off export: the scanner's non-code classes.
        self.project.write("plans/sketch/Copy.swift", test_body)
        self.project.write("design_handoff_app/support/Copy.swift", test_body)
        code, out = self.project.hook("pre-push", "--seat", "jscpd", env=env)
        self.assertEqual(code, 0, out)
        # A repeated block in a plan or a note is not duplicated code: not a clone.
        self.project.write("docs/plan.md", "## Steps\n" + "\n".join(f"- step {i}: compute the value, add it to the total, log it" for i in range(20)) + "\n")
        self.project.write("docs/notes.md", "## Steps again\n" + "\n".join(f"- step {i}: compute the value, add it to the total, log it" for i in range(20)) + "\n")
        code, out = self.project.hook("pre-push", "--seat", "jscpd", env=env)
        self.assertEqual(code, 0, out)
        # A copied 24-line block is a new clone: refused in the seat's own line.
        self.project.write("Sources/App/Two.swift", "import Foundation\nfunc two(input: Int) -> Int {\n    var total = 0\n" + BLOCK + "    return total\n}\n")
        code, out = self.project.hook("pre-push", "--seat", "jscpd", env=env)
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL pre-push", out)
        self.assertIn(":jscpd: duplicated code", out)
        self.assertIn("Two.swift", out)
        self.assertIn("the push was refused", out)

    def test_the_first_push_after_adoption_holds_only_lines_from_the_adoption_on(self):
        # A literal committed BEFORE the adoption is legacy; one committed after is refused.
        # The "remote" is a ref at the pre-adoption commit (a real push would meet the installed hook).
        sh(self.project.path, "git", "remote", "add", "origin", self.project.path)
        sh(self.project.path, "git", "update-ref", "refs/remotes/origin/main", "HEAD")
        sh(self.project.path, "git", "branch", "-q", "--set-upstream-to=origin/main")
        self.addCleanup(sh, self.project.path, "git", "remote", "remove", "origin")
        # The literal is committed alone, before the adoption files (still untracked here) are.
        self.project.write("Sources/App/Views/OldView.swift", PLANTED_VIEW.replace("HomeView", "OldView"))
        sh(self.project.path, "git", "add", "Sources/App/Views/OldView.swift")
        sh(self.project.path, "git", "-c", "core.hooksPath=.git/hooks", "commit", "-q", "-m", "before the checks existed")
        self.project.commit("adopt")
        code, out = self.project.hook("pre-push", "--seat", "rules-scan")
        self.assertEqual(code, 0, out)
        self.project.write("Sources/App/Views/NewView.swift", PLANTED_VIEW.replace("HomeView", "NewView"))
        self.project.commit("after")
        code, out = self.project.hook("pre-push", "--seat", "rules-scan")
        self.assertEqual(code, 1, out)
        self.assertIn("NewView.swift", out)
        self.assertNotIn("OldView.swift", out)

    def test_two_pushes_in_one_checkout_are_serialised_and_a_stale_lock_is_broken(self):
        # A held lock makes the second push wait rather than build alongside the first.
        lock = os.path.join(self.project.path, ".git", "coast-eng-standards-push.lock")
        os.makedirs(lock, exist_ok=True)   # a live lock: just made (its age is the directory's own mtime)
        waiting = self.start_push()
        said = self.gate_says(waiting, "another push is running in this checkout")
        self.assertIsNone(waiting.poll(), "the second push must wait for the lock, not run alongside the first")
        self.stop_push(waiting)
        self.assertTrue(said, "the waiting push says why it waits")
        shutil.rmtree(lock, ignore_errors=True)
        # Age alone cannot release another live process's lock.
        os.makedirs(os.path.join(lock, f"pid-{os.getpid()}"))
        two_hours_ago = time.time() - 7200
        os.utime(lock, (two_hours_ago, two_hours_ago))
        waiting = self.start_push()
        said = self.gate_says(waiting, "another push is running in this checkout")
        self.stop_push(waiting)
        self.assertTrue(said, "a long-running push keeps its lock")
        self.assertTrue(os.path.isdir(os.path.join(lock, f"pid-{os.getpid()}")))
        shutil.rmtree(lock)
        # A lock left behind by a dead push is broken, not waited on for ever.
        os.makedirs(lock, exist_ok=True)
        os.utime(lock, (two_hours_ago, two_hours_ago))
        stale = self.start_push()
        said = self.gate_says(stale, "breaking a push lock left behind")
        self.stop_push(stale)
        self.assertTrue(said, "a lock two hours old is broken")
        shutil.rmtree(lock, ignore_errors=True)

    def gate_says(self, push, words, seconds=60):
        """Read this push's output even if the hook already renamed its temporary log."""
        deadline = time.monotonic() + seconds
        output = b""
        while (left := deadline - time.monotonic()) > 0:
            if not select.select([push.stdout], [], [], left)[0]:
                break
            chunk = os.read(push.stdout.fileno(), 4096)
            if not chunk:
                break
            output += chunk
            if words.encode() in output:
                return True
        return False

    def start_push(self):
        """The pre-push hook as git would run it, in a process group of its own."""
        # SIGKILL in stop_push prevents shell traps from removing this run's files.
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        return subprocess.Popen(["sh", os.path.join(self.project.path, ".githooks", "pre-push"), "origin", "x"],
                                cwd=self.project.path, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, env=clean_env(TMPDIR=scratch.name), start_new_session=True)

    def stop_push(self, push):
        """Kills the hook's whole process group and returns what it printed. The hook runs itself
        again under tee, so killing only the first shell leaves the second one holding the pipe,
        and reading the output then waits for as long as that shell waits on the lock."""
        try:
            os.killpg(push.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):   # the group already exited (macOS says EPERM for a zombie leader)
            pass
        return push.communicate()[0]

    def test_a_tsconfig_with_comments_and_a_path_star_is_read_correctly(self):
        # one adopting web project maps "@/*" to ["./src/*"]. A comment stripper that does not know
        # what a string is reads the /* inside that path as a comment, eats the rest of the
        # file, and the gate refuses the push claiming strict is not set when it is.
        import importlib.util
        spec = importlib.util.spec_from_file_location("jsonc", os.path.join(CHECKS_DIR, "jsonc.py"))
        jsonc = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(jsonc)
        text = """{
          // the compiler
          "compilerOptions": {
            "strict": true,   /* every check on */
            "paths": { "@/*": ["./src/*"], "~/*": ["./lib/*"] },
          },
          "include": ["next-env.d.ts"],
        }"""
        data = json.loads(jsonc.strip(text))
        self.assertIs(data["compilerOptions"]["strict"], True)
        self.assertEqual(data["compilerOptions"]["paths"]["@/*"], ["./src/*"], "the path survived the comment stripper")
        self.assertEqual(data["include"], ["next-env.d.ts"], "the trailing commas were dropped")
        # A string containing a comment opener is left alone.
        kept = json.loads(jsonc.strip('{"url": "https://example.com/a", "glob": "src/**/*.ts"}'))
        self.assertEqual(kept["url"], "https://example.com/a")
        self.assertEqual(kept["glob"], "src/**/*.ts")

    def test_installed_ruleset_seat_reads_active_rules_and_accepts_zero_required_reviews(self):
        # Run the installed shell hook. Python alone cannot prove its quotes survive the shell.
        with tempfile.TemporaryDirectory() as folder:
            stub = os.path.join(folder, "gh")
            with open(stub, "w", encoding="utf-8") as handle:
                handle.write("""#!/bin/sh
case "$1 $2" in
  "repo view") echo org/sample ;;
  "api repos/org/sample") echo '{"default_branch":"trunk"}' ;;
  "api repos/org/sample/rulesets") echo '[{"id":42,"enforcement":"active"}]' ;;
  "api repos/org/sample/rulesets/42") echo "$RULESET" ;;
  *) exit 1 ;;
esac
""")
            os.chmod(stub, 0o755)
            env = clean_env()
            env["PATH"] = folder + os.pathsep + env["PATH"]
            ref = {"include": ["refs/heads/trunk"], "exclude": []}
            ruleset = {"name": "Protected", "conditions": {"ref_name": ref}, "bypass_actors": [],
                       "rules": [{"type": "pull_request", "parameters": {"required_approving_review_count": 0}},
                                 {"type": "deletion"}, {"type": "non_fast_forward"}]}

            def run():
                env["RULESET"] = json.dumps(ruleset)
                return self.project.hook("pre-push", "--seat", "gh-ruleset", env=env)

            code, out = run()
            self.assertEqual(code, 0, out)
            self.assertIn("trunk of org/sample is protected", out)
            self.assertIn("requires no status checks", out)
            ref["include"] = ["~DEFAULT_BRANCH"]
            ruleset["rules"].append({"type": "required_status_checks"})
            code, out = run()
            self.assertEqual(code, 0, out)
            self.assertNotIn("requires no status checks", out)
            ref["include"] = ["~ALL"]
            ref["exclude"] = ["refs/heads/**/tr*"]
            code, out = run()
            self.assertEqual(code, 1, out)
            self.assertIn("FAIL pre-push github:0:gh-ruleset:", out)
            ref["exclude"] = []
            ruleset["bypass_actors"] = [{"actor_type": "Team"}]
            self.assertEqual(run()[0], 1)
            del ruleset["bypass_actors"]
            code, out = run()
            self.assertEqual(code, 0, out)
            self.assertIn("not checked", out)
            self.assertNotIn("is protected by", out)
            ruleset["bypass_actors"] = []
            ruleset["rules"].pop(0)
            self.assertEqual(run()[0], 1)

    def test_pre_push_rules_scan_seat_runs_the_scanner_on_the_tree(self):
        code, out = self.project.hook("pre-push", "--seat", "rules-scan")
        self.assertEqual(code, 0, out)
        self.assertIn("gate: rules-scan (tree + ratchets)", out)
        self.assertIn("PASS rules", out)

    def test_every_ratcheted_run_passes_a_listing_variable_or_nothing_as_measured(self):
        # Criterion: a bare word in the measured slot is read as a file path, and the
        # Xcode build seat failed every push with "No such file or directory: 'count_warnings'".
        with open(os.path.join(ENFORCEMENT_DIR, "hooks", "pre-push")) as handle:
            calls = re.findall(r"ratcheted_run (\S+) (\S+)", handle.read())
        self.assertTrue(calls)
        for seat, measured in calls:
            if seat == "\"$id\"" or seat.startswith("build-warnings"):
                self.assertTrue(measured in ('""', '"$measured"') or measured.startswith('"$'),
                                f"ratcheted_run {seat} passes {measured} as its measured listing")

    def test_pre_push_names_every_tool_the_battery_manifest_claims(self):
        with open(os.path.join(CHECKS_DIR, "battery.json")) as handle:
            battery = json.load(handle)
        text = self.project.read(".githooks/pre-push")
        for platform, entry in battery["platforms"].items():
            for tool, spec in entry.get("tools", {}).items():
                self.assertEqual(spec["runner"], "enforcement/hooks/pre-push", (platform, tool))
                self.assertIn(tool, text, f"pre-push never mentions {tool}")


if __name__ == "__main__":
    unittest.main()


def release_tarball(path, number, replaced=None):
    """A release tarball of the working tree (what GitHub serves for a tag), named and prefixed as GitHub does.
    ``replaced`` maps a root file's name to the text the tarball carries instead of the tree's."""
    import io
    import tarfile
    replaced = replaced or {}
    with tarfile.open(path, "w:gz") as tar:
        for name in sorted(os.listdir(REPO_ROOT)):
            if name in (".git", ".pytest_cache"):
                continue
            if name in replaced:
                data = replaced[name].encode("utf-8")
                member = tarfile.TarInfo(f"coast-engineering-standards-{number}/{name}")
                member.size = len(data)
                tar.addfile(member, io.BytesIO(data))
                continue
            tar.add(os.path.join(REPO_ROOT, name), arcname=f"coast-engineering-standards-{number}/{name}",
                    filter=lambda m: None if "__pycache__" in m.name else m)


def later_release(folder, number):
    """A release tarball of the working tree published under ``number`` (its CHECKS-VERSION and a changelog
    section say so), and the path of a file holding that number, as main's CHECKS-VERSION would."""
    with open(os.path.join(REPO_ROOT, "CHANGELOG.md"), encoding="utf-8") as handle:
        changelog = handle.read().replace("## Unreleased\n", f"## Unreleased\n\n## {number} — 2026-01-01\n\nA later release.\n", 1)
    release_tarball(os.path.join(folder, f"v{number}.tar.gz"), number,
                    replaced={"CHECKS-VERSION": number + "\n", "CHANGELOG.md": changelog})


class ReleaseTests(unittest.TestCase):
    """The version a project records, and installing from a fetched release with no clone."""

    def test_the_version_is_the_number_in_checks_version_plus_the_commit_when_not_at_a_tag(self):
        with open(os.path.join(REPO_ROOT, "CHECKS-VERSION"), encoding="utf-8") as handle:
            number = handle.read().strip()
        self.assertRegex(number, r"^\d+\.\d+\.\d+$")
        version = adopt.standards_version()
        self.assertTrue(version == number or version.startswith(number + "+"), version)
        tags = sh(REPO_ROOT, "git", "tag", "--points-at", "HEAD").split()
        self.assertEqual(version == number, f"v{number}" in tags)

    def test_release_fetches_a_tarball_into_the_cache_and_installs_from_it(self):
        # A release tarball of this tree, served from a file:// base: what GitHub serves for a tag.
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        with open(os.path.join(REPO_ROOT, "CHECKS-VERSION"), encoding="utf-8") as handle:
            number = handle.read().strip()
        releases = os.path.join(work.name, "releases")
        os.makedirs(releases)
        release_tarball(os.path.join(releases, f"v{number}.tar.gz"), number)
        cache = os.path.join(work.name, "cache")
        project = Project()
        self.addCleanup(project.cleanup)
        env = clean_env(COAST_STANDARDS_RELEASES="file://" + releases + "/", COAST_STANDARDS_CACHE=cache)
        done = subprocess.run([sys.executable, os.path.join(REPO_ROOT, "enforcement", "adopt.py"), project.path,
                               "--release", number, "--platform", "ios", "--by", "Tester", "--today", "2099-09-04"],
                              capture_output=True, text=True, env=env)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn(f"installing Coast Engineering Standards {number} from {os.path.join(cache, number)}", done.stdout)
        self.assertTrue(os.path.isfile(os.path.join(cache, number, "enforcement", "adopt.py")))
        self.assertEqual(project.read(".coast-eng-standards/standards-version").strip(), number, "a tarball copy is the release itself")
        self.assertTrue(os.path.isfile(os.path.join(project.path, ".githooks", "pre-push")))
        context = project.read("CLAUDE.md")
        self.assertNotIn(cache, context)
        self.assertIn(f"/blob/v{number}/", context)
        self.assertIn("@./.coast-eng-standards/rules/00-priority-rules.md", context)
        # Fetched once: a second run with the tarball gone still installs from the cache.
        os.remove(os.path.join(releases, f"v{number}.tar.gz"))
        again = subprocess.run([sys.executable, os.path.join(REPO_ROOT, "enforcement", "adopt.py"), project.path,
                                "--release", number, "--today", "2099-09-04"], capture_output=True, text=True, env=env)
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)

    def test_a_mislabelled_release_is_refused(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        releases = os.path.join(work.name, "releases")
        os.makedirs(releases)
        release_tarball(os.path.join(releases, "v9.9.9.tar.gz"), "9.9.9")
        project = Project()
        self.addCleanup(project.cleanup)
        env = clean_env(COAST_STANDARDS_RELEASES="file://" + releases + "/", COAST_STANDARDS_CACHE=os.path.join(work.name, "cache"))
        done = subprocess.run([sys.executable, os.path.join(REPO_ROOT, "enforcement", "adopt.py"), project.path,
                               "--release", "9.9.9", "--platform", "ios"], capture_output=True, text=True, env=env)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("release 9.9.9 says it is", done.stderr)


class SelfUpdateTests(unittest.TestCase):
    """auto_update: a project on an older release moves itself to the newest one and commits it (self_update.py)."""

    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        with open(os.path.join(REPO_ROOT, "CHECKS-VERSION"), encoding="utf-8") as handle:
            self.older = handle.read().strip()
        # The newest release is the next patch of the one this tree carries: an update never crosses a major.
        major, minor, patch = (int(part) for part in self.older.split("."))
        self.major = major
        self.number = f"{major}.{minor}.{patch + 1}"
        self.releases = os.path.join(self.work.name, "releases")
        os.makedirs(self.releases)
        later_release(self.releases, self.number)
        self.version_file = os.path.join(self.work.name, "CHECKS-VERSION")
        with open(self.version_file, "w", encoding="utf-8") as handle:
            handle.write(self.number + "\n")
        self.env = clean_env(COAST_STANDARDS_RELEASES="file://" + self.releases + "/",
                             COAST_STANDARDS_VERSION_URL="file://" + self.version_file,
                             COAST_STANDARDS_CACHE=os.path.join(self.work.name, "cache"),
                             # As on CI: nothing outside the updater stops Python writing __pycache__.
                             PYTHONDONTWRITEBYTECODE=None)
        self.project = Project()
        self.addCleanup(self.project.cleanup)
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        # An older release: the version file says so, and one check the new release carries is missing.
        self.project.write(".coast-eng-standards/standards-version", self.older + "\n")
        signatures = json.loads(self.project.read(".coast-eng-standards/checks/rules_signatures.json"))
        self.dropped = signatures["signatures"].pop(0)["id"]
        self.project.write(".coast-eng-standards/checks/rules_signatures.json", json.dumps(signatures, indent=2) + "\n")
        self.project.commit("on an older release")

    def run_update(self):
        done = subprocess.run([sys.executable, os.path.join(self.project.path, ".coast-eng-standards", "checks", "self_update.py")],
                              cwd=self.project.path, capture_output=True, text=True, env=self.env)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done.stdout

    def test_an_older_project_updates_commits_and_is_told_what_to_fix(self):
        out = self.run_update()
        self.assertIn(f"Coast Engineering Standards updated itself: {self.older} → {self.number}.", out)
        self.assertEqual(self.project.read(".coast-eng-standards/standards-version").strip(), self.number)
        self.assertEqual(sh(self.project.path, "git", "log", "-1", "--format=%s"), f"Coast Engineering Standards {self.older} → {self.number} (self-update)")
        self.assertEqual(sh(self.project.path, "git", "status", "--porcelain"), "", "the update is committed, nothing left over")
        self.assertIn(f"New or changed checks: {self.dropped}", out)
        self.assertIn("a 3 or less", out)
        self.assertIn("only within the authorized task", out)
        self.assertNotIn("before other work", out)
        self.assertIn("A 5 or more", out)
        self.assertIn("ask the builder", out)
        self.assertIn(f"## {self.number}", out, "the changelog of the releases in between")
        # Already on the newest: nothing to say, nothing written.
        self.assertEqual(self.run_update().strip(), "Coast Engineering Standards: this project carries the newest release.")

    def test_uncommitted_update_reports_the_problem_without_assigning_new_work(self):
        self.project.write(".git/index.lock", "busy")
        out = self.run_update()
        self.assertIn("could not be committed", out)
        self.assertNotIn("before other work", out)

    def test_auto_update_off_keeps_the_release(self):
        config = json.loads(self.project.read(".coast-eng-standards/config.json"))
        config["auto_update"] = False
        self.project.write(".coast-eng-standards/config.json", json.dumps(config, indent=2) + "\n")
        self.project.commit("auto_update off")
        out = self.run_update()
        self.assertIn(f"auto_update is off (config): this session follows {self.older}.", out)
        self.assertEqual(self.project.read(".coast-eng-standards/standards-version").strip(), self.older)

    def test_auto_update_defers_when_the_checkout_has_unfinished_work(self):
        p = self.project
        p.write("untracked.md", "Keep this")
        p.write("CLAUDE.md", "Work in progress")
        sh(p.path, "git", "add", "CLAUDE.md")
        p.write("CLAUDE.md", "More edits")
        before = p.snapshot()
        head = sh(p.path, "git", "rev-parse", "HEAD")
        self.assertIn("local changes", self.run_update())
        self.assertEqual(before, p.snapshot())
        self.assertEqual(sh(p.path, "git", "show", ":CLAUDE.md"), "Work in progress")
        self.assertEqual(sh(p.path, "git", "rev-parse", "HEAD"), head)

    def test_an_incomplete_cache_is_never_deleted_by_the_installer(self):
        folder = os.path.join(self.work.name, "cache", self.number)
        os.makedirs(folder)
        private = os.path.join(folder, "notes")
        with open(private, "w") as handle:
            handle.write("keep")
        self.assertIn("cache", self.run_update())
        with open(private) as handle:
            self.assertEqual(handle.read(), "keep")
        self.assertEqual(self.project.read(".coast-eng-standards/standards-version").strip(), self.older)

    def check_edit_during_update(self, command):
        tool = os.path.join(self.work.name, "project-tool")
        with open(tool, "w") as handle:
            handle.write(f"#!/bin/sh\n{command}\n")
        os.chmod(tool, 0o755)
        self.env["JSCPD_BIN"] = tool
        head = sh(self.project.path, "git", "rev-parse", "HEAD")
        self.assertIn("nothing committed", self.run_update())
        self.assertEqual(sh(self.project.path, "git", "rev-parse", "HEAD"), head)
        self.assertEqual(sh(self.project.path, "git", "diff", "--cached", "--name-only"), "")

    def test_edits_during_installation_are_never_swept_into_the_update(self):
        self.check_edit_during_update("echo private > notes.txt")
        self.assertEqual(self.project.read("notes.txt"), "private\n")

    def test_a_detached_review_stays_on_the_selected_revision(self):
        p = self.project
        sh(p.path, "git", "switch", "--detach")
        head = sh(p.path, "git", "rev-parse", "HEAD")
        self.assertIn("detached", self.run_update())
        self.assertEqual(sh(p.path, "git", "rev-parse", "HEAD"), head)
        self.assertEqual(sh(p.path, "git", "status", "--porcelain"), "")

    def test_an_edit_to_an_installed_file_after_it_was_written_is_left_for_review(self):
        self.check_edit_during_update("echo 'Local edit' >> CLAUDE.md")
        self.assertIn("Local edit", self.project.read("CLAUDE.md"))

    def test_when_the_remote_already_carries_it_the_session_merges_instead(self):
        origin = os.path.join(self.work.name, "origin.git")
        sh(self.work.name, "git", "init", "-q", "--bare", "-b", "main", origin)
        sh(self.project.path, "git", "remote", "add", "origin", origin)
        self.project.write(".coast-eng-standards/standards-version", self.number + "\n")
        self.project.commit("newest")
        sh(self.project.path, "git", "-c", "core.hooksPath=.git/hooks", "push", "-q", "origin", "main")
        sh(self.project.path, "git", "reset", "-q", "--hard", "HEAD~1")
        out = self.run_update()
        self.assertIn(f"Coast Engineering Standards {self.number} is already on origin/main", out)
        self.assertIn("Do not re-apply the new rules here", out)
        self.assertEqual(self.project.read(".coast-eng-standards/standards-version").strip(), self.older, "nothing installed here")

    def test_offline_it_says_so_and_moves_on(self):
        self.env["COAST_STANDARDS_VERSION_URL"] = "file://" + os.path.join(self.work.name, "missing")
        out = self.run_update()
        self.assertIn("could not check for a newer release", out)
        self.assertIn(f"this session follows {self.older}", out)

    def test_a_missing_tag_falls_back_to_main_when_main_is_that_version(self):
        os.rename(os.path.join(self.releases, f"v{self.number}.tar.gz"), os.path.join(self.releases, "main.tar.gz"))
        self.env["COAST_STANDARDS_MAIN_ARCHIVE"] = "file://" + os.path.join(self.releases, "main.tar.gz")
        out = self.run_update()
        self.assertIn(f"updated itself: {self.older} → {self.number}", out)

    def publish(self, number):
        """Make ``number`` the newest release."""
        later_release(self.releases, number)
        with open(self.version_file, "w", encoding="utf-8") as handle:
            handle.write(number + "\n")

    def test_a_new_major_version_is_never_installed_by_the_update(self):
        newest = f"{self.major + 1}.0.0"
        self.publish(newest)
        before = sh(self.project.path, "git", "rev-parse", "HEAD")
        out = self.run_update()
        self.assertIn(f"Coast Engineering Standards {newest} is a new major version (this project carries {self.older}).", out)
        self.assertIn(f"this session follows {self.older}", out)
        self.assertIn(f"--release {newest}", out)
        self.assertNotIn("updated itself", out)
        self.assertEqual(self.project.read(".coast-eng-standards/standards-version").strip(), self.older, "nothing installed")
        self.assertEqual(sh(self.project.path, "git", "rev-parse", "HEAD"), before, "nothing committed")
        self.assertEqual(sh(self.project.path, "git", "status", "--porcelain"), "", "nothing written")
        self.assertFalse(os.path.isdir(os.path.join(self.work.name, "cache", newest)), "the major is not even fetched")

    def test_a_later_major_is_held_however_far_ahead_it_is(self):
        newest = f"{self.major + 2}.4.1"
        self.publish(newest)
        self.assertIn(f"Coast Engineering Standards {newest} is a new major version", self.run_update())
        self.assertEqual(self.project.read(".coast-eng-standards/standards-version").strip(), self.older)

    def test_a_major_the_remote_already_carries_is_merged_not_held(self):
        newest = f"{self.major + 1}.0.0"
        self.publish(newest)
        origin = os.path.join(self.work.name, "origin.git")
        sh(self.work.name, "git", "init", "-q", "--bare", "-b", "main", origin)
        sh(self.project.path, "git", "remote", "add", "origin", origin)
        self.project.write(".coast-eng-standards/standards-version", newest + "\n")
        self.project.commit("the major, adopted on purpose")
        sh(self.project.path, "git", "-c", "core.hooksPath=.git/hooks", "push", "-q", "origin", "main")
        sh(self.project.path, "git", "reset", "-q", "--hard", "HEAD~1")
        out = self.run_update()
        self.assertIn(f"Coast Engineering Standards {newest} is already on origin/main", out)
        self.assertNotIn("is a new major version", out)


class ReleasesModuleTests(unittest.TestCase):
    def test_only_matching_releases_in_real_cache_directories_are_reused(self):
        from unittest import mock
        sys.path.insert(0, CHECKS_DIR)
        import releases
        with tempfile.TemporaryDirectory() as cache, mock.patch.object(releases, "CACHE_DIR", cache):
            folder = os.path.join(cache, "3.0.0")
            os.makedirs(os.path.join(folder, "enforcement"))
            with open(os.path.join(folder, "CHECKS-VERSION"), "w") as handle:
                handle.write("3.0.0")
            with open(os.path.join(folder, "enforcement", "adopt.py"), "w") as handle:
                handle.write("# installer")
            self.assertEqual(releases.fetch_release("3.0.0"), folder)
            os.rename(folder, os.path.join(cache, "3.0.2"))
            os.symlink(os.path.join(cache, "3.0.2"), folder)
            for version in ("3.0.0", "3.0.2", "../3.0.0"):
                with self.subTest(version=version), self.assertRaises(releases.ReleaseError):
                    releases.fetch_release(version)

    def test_versions_compare_as_numbers_and_ignore_the_commit(self):
        sys.path.insert(0, CHECKS_DIR)
        import releases
        self.assertTrue(releases.is_newer("2.0.10", "2.0.9+abc"))
        self.assertFalse(releases.is_newer("2.0.2", "2.0.2+83415d234793"))
        self.assertFalse(releases.is_newer("not a version", "1.0.0"))
        self.assertTrue(releases.is_newer("1.0.0", "unknown"))
