"""Tests for check_rules.py (enforcement task E1.1).

A synthetic git repository shaped like a Coast-scaffolded iOS project proves
every mode and every mechanism with zero spend: a hatch on an added line
fails, the same hatch under a plan-approved deviation passes, a governed
exception passes, tests are exempt, a governance-only diff passes, the
ratchet refuses a rise and a fall, advisories never fail, the import
matrix judges a feature-imports-feature package, and every folded
native-pattern signature has a fail plant that hits and a pass plant that
does not.

Run from the repo root:  python3 -m unittest discover -s enforcement/checks/tests
"""

import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

CHECKS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLANTS = os.path.join(CHECKS_DIR, "tests", "plants")
sys.path.insert(0, CHECKS_DIR)

import check_rules as cr  # noqa: E402
import import_matrix as im  # noqa: E402

# A git hook hands its children GIT_DIR and GIT_INDEX_FILE (always, in a linked
# worktree). The throwaway repositories below must never see them, or every
# `git` call here — and the scanner's own, run in-process — lands in the hook's
# repository instead: this file once committed its fixtures onto the branch
# being committed. Dropped once, for the whole test process.
for _name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
              "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_PREFIX", "GIT_NAMESPACE"):
    os.environ.pop(_name, None)

SCRIM = 'struct StatusPanel { var scrim: some View { Color.black.opacity(0.4) } }\n'
CLEAN = 'struct StatusPanel: View { var body: some View { Text(Copy.title) } }\n'


def sh(cwd, *args):
    env = dict(os.environ, GIT_AUTHOR_NAME="T", GIT_AUTHOR_EMAIL="t@x", GIT_COMMITTER_NAME="T", GIT_COMMITTER_EMAIL="t@x")
    result = subprocess.run(args, cwd=cwd, capture_output=True, text=True, env=env)
    if result.returncode != 0:
        raise RuntimeError(f"{args} failed:\n{result.stderr}")
    return result.stdout.strip()


class Repo:
    """A throwaway git repository the scanner runs inside."""

    def __init__(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = self.dir.name
        sh(self.path, "git", "init", "-q", "-b", "main")
        self.write("Package.swift", "// swift-tools-version:6.0\n")
        self.write("Sources/App/App.swift", "import SwiftUI\n@main struct App {}\n")
        self.commit("start")

    def write(self, relative, content):
        full = os.path.join(self.path, relative)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as handle:
            handle.write(content if isinstance(content, str) else json.dumps(content, indent=2))

    def commit(self, message):
        sh(self.path, "git", "add", "-A")
        sh(self.path, "git", "commit", "-q", "-m", message)
        return sh(self.path, "git", "rev-parse", "HEAD")

    def run(self, *argv):
        out = io.StringIO()
        cwd = os.getcwd()
        os.chdir(self.path)
        try:
            with redirect_stdout(out):
                code = cr.main(list(argv))
        except SystemExit as stop:   # a broken baseline file exits early, like the real process
            code = stop.code
        finally:
            os.chdir(cwd)
        return code, out.getvalue()

    def cleanup(self):
        self.dir.cleanup()


def proof(deviations):
    return {"proof_schema_version": 1, "feature_id": "F-1", "plan_approval": [
        {"verdict": "approved", "context": {"approved_native_deviations": deviations}}]}


class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.repo = Repo()
        self.addCleanup(self.repo.cleanup)

    def test_reports_index_pending_and_untouched_tree_failures_together(self):
        self.repo.write("Modules/Sources/Today/Dashboard.swift",
                        "struct Dashboard: SwiftUI.View {\n @Query var rows: [Row]\n}\n")
        self.repo.commit("old screen")
        self.repo.write("Sources/App/Draft.swift", "public struct Draft {}\n")
        sh(self.repo.path, "git", "add", "Sources/App/Draft.swift")
        self.repo.write("Sources/App/Draft.swift", "/// A draft.\npublic struct Draft {}\n")
        self.repo.write("Sources/App/HomeView.swift",
                        'struct HomeView: View { var body: some View { Text("Save now") } }\n')
        tree = sh(self.repo.path, "git", "write-tree")
        code, out = self.repo.run("--preflight", "--platform", "ios", "--only",
                                  "doc-comments,ui-string-literal,layer-import")
        self.assertEqual(1, code, out)
        self.assertIn("Draft.swift:1:doc-comments: staged snapshot", out)
        self.assertIn("HomeView.swift:1:ui-string-literal", out)
        self.assertIn("Dashboard.swift:2:layer-import", out)
        self.assertEqual(tree, sh(self.repo.path, "git", "write-tree"))

    def test_a_check_run_by_hand_leaves_no_bytecode_beside_the_checks(self):
        """A person runs these without the hooks' environment. A ``__pycache__`` left beside the checks
        is an untracked file, and ``nightly.py verify`` refuses a checkout that has one."""
        shipped = os.path.join(self.repo.path, ".coast-eng-standards", "checks")
        shutil.copytree(CHECKS_DIR, shipped, ignore=shutil.ignore_patterns("__pycache__", "tests"))
        self.repo.commit("the checks")
        env = {name: value for name, value in os.environ.items() if name != "PYTHONDONTWRITEBYTECODE"}
        for argv in (["check_rules.py", "--preflight", "--platform", "ios"],
                     ["check_rules.py", "--files", "Sources/App/App.swift", "--platform", "ios"],
                     ["check_doc_comments.py", "--tree", "--platform", "ios"],
                     ["import_matrix.py", "--platform", "ios"],
                     ["scope.py", "--help"], ["config.py", "--sh"]):
            done = subprocess.run([sys.executable, os.path.join(shipped, argv[0]), *argv[1:]], cwd=self.repo.path,
                                  capture_output=True, text=True, env=env)
            self.assertNotIn("Traceback", done.stderr, argv)
            self.assertEqual("", sh(self.repo.path, "git", "status", "--porcelain"), argv)

    def test_every_check_a_person_can_run_switches_bytecode_off_before_it_imports_a_neighbour(self):
        names = sorted(name[:-3] for name in os.listdir(CHECKS_DIR) if name.endswith(".py"))
        neighbour = re.compile(r"^\s*(?:import|from) (?:" + "|".join(names) + r")\b", re.MULTILINE)
        for name in names:
            with open(os.path.join(CHECKS_DIR, name + ".py"), encoding="utf-8") as handle:
                text = handle.read()
            first = neighbour.search(text)
            if '__name__ == "__main__"' not in text or not first:
                continue
            switch = text.find("sys.dont_write_bytecode = True")
            self.assertTrue(0 <= switch < first.start(), f"{name}.py imports a neighbour before it switches bytecode off")

    def test_swift_storage_uses_the_selected_snapshot_and_finds_extensions(self):
        path = "Modules/Sources/AddFood/AddFoodSearchView+Actions.swift"
        self.repo.write(path, "extension AddFoodSearchView {\n context.insert(row)\n"
                        " try context.save()\n context.delete(row)\n}\n")
        head = self.repo.commit("writes")
        self.repo.write(path, "extension AddFoodSearchView { func act() { reader.save(row) } }\n")
        code, out = self.repo.run("HEAD~1", head, "--platform", "ios", "--only", "layer-import")
        self.assertEqual(1, code, out)
        self.assertEqual(out.count("FAIL rules "), 3)
        self.repo.write(path, "extension AddFoodSearchView { @FetchRequest var rows: Rows }\n")
        sh(self.repo.path, "git", "add", path)
        self.repo.write(path, "extension AddFoodSearchView { var rows: Rows { reader.rows } }\n")
        for mode in ("--staged", "--preflight"):
            code, out = self.repo.run(mode, "--platform", "macos", "--only", "layer-import")
            self.assertEqual(1, code, out)
            self.assertIn(path + ":1:layer-import", out)

    def test_contexts_and_qualified_queries_without_imports(self):
        self.repo.write("Sources/App/AnyName.swift",
                        "struct Home: View {\n @SwiftData.Query var items: [Item]\n"
                        " @Environment(\\.modelContext) var store\n"
                        " @SectionedFetchRequest var rows: Rows\n}\n")
        code, out = self.repo.run("--tree", "--platform", "ios", "--only", "layer-import")
        self.assertEqual(1, code, out)
        self.assertEqual(out.count("FAIL rules "), 3)

    def test_storage_layer_and_injected_services_pass(self):
        self.repo.write("Modules/Sources/Data/Reader.swift",
                        "import SwiftData\nstruct Reader { func save() { try context.save() } }\n")
        self.repo.write("Sources/App/NotesView.swift",
                        'struct NotesView: View { /* nested /* */ @Query */\n'
                        ' let sample = #"context.insert(item)"# // @FetchRequest\n'
                        ' func act() { reader.save(item) }\n}\n')
        self.repo.write("Tests/FakeView.swift", "import SwiftData\n")
        for platform in ("ios", "macos"):
            code, out = self.repo.run("--preflight", "--platform", platform, "--only", "layer-import")
            self.assertEqual(0, code, out)


    def test_record_names_do_not_make_a_storage_target_a_screen(self):
        self.repo.write("Sources/Archive/LedgerReader.swift",
                        "public import Foundation\nimport GRDB\nextension PlanItemRow {}\n")
        self.repo.write("Sources/Archive/RunHosting.swift", "import GRDB\nextension RunLeaseRow {}\n")
        self.repo.write("Sources/Archive/SummaryRow.swift", "import GRDB\nstruct SummaryRow {}\n")
        self.repo.write("Sources/Display/Panel.swift",
                        "import Archive\nstruct Home: SwiftUI.View { var body: some View { EmptyView() } }\n")
        code, out = self.repo.run("--tree", "--platform", "macos", "--only", "layer-import")
        self.assertEqual(code, 0, out)

    def test_record_conformance_resolves_a_value_in_an_unchanged_target(self):
        domain = "Sources/Domain/GapCard.swift"
        record = "Sources/Records/Conformance.swift"
        self.repo.write(domain, "public struct GapCard: Codable, Sendable { public var id: String }\n")
        base = self.repo.commit("domain value")
        self.repo.write(record, "import Domain\ninternal import GRDB\nextension GapCard: FetchableRecord {}\n")
        sh(self.repo.path, "git", "add", record)
        for mode in (("--tree",), ("--files", record), ("--preflight",), ("HEAD", "WORKTREE")):
            with self.subTest(mode=mode):
                code, out = self.repo.run(*mode, "--platform", "macos", "--only", "layer-import")
                self.assertEqual(code, 0, out)

        # The index and committed comparison must not use this unstaged replacement.
        self.repo.write(domain, "public struct GapCard: SwiftUI.View {}\n")
        code, out = self.repo.run("--staged", "--platform", "ios", "--only", "layer-import")
        self.assertEqual(code, 0, out)
        sh(self.repo.path, "git", "commit", "-qm", "record conformance")
        code, out = self.repo.run(base, "HEAD", "--platform", "ios", "--only", "layer-import")
        self.assertEqual(code, 0, out)
        code, out = self.repo.run("--tree", "--platform", "ios", "--only", "layer-import")
        self.assertEqual(code, 1, out)
        self.assertIn(record + ":2:layer-import", out)

    def test_same_named_types_resolve_to_the_imported_or_qualified_target(self):
        self.repo.write("Sources/Domain/Value.swift", "public struct SummaryCard {}\n")
        self.repo.write("Sources/Display/Component.swift", "public struct SummaryCard: View {}\n")
        self.repo.commit("a value and a view share a name")
        path = "Sources/Records/Storage.swift"
        for imports, name, expected in (("import Domain", "SummaryCard", 0),
                                        ("import Domain\nimport Display", "Domain.SummaryCard", 0),
                                        ("import Display", "SummaryCard", 1)):
            with self.subTest(imports=imports, name=name):
                self.repo.write(path, f"import GRDB\n{imports}\nextension {name}: FetchableRecord {{}}\n")
                code, out = self.repo.run("--files", path, "--platform", "ios", "--only", "layer-import")
                self.assertEqual(code, expected, out)

    def test_an_external_view_keeps_its_guard_when_only_examples_declare_the_name(self):
        self.repo.write("Tests/Fake.swift", "struct SearchPanel {}\n")
        self.repo.write("Sources/Domain/Examples.swift",
                        '// struct SearchPanel {}\nlet example = "struct SearchPanel {}"\n')
        self.repo.write("Sources/Records/Storage.swift", "import GRDB\nextension SearchPanel {}\n")
        code, out = self.repo.run("--tree", "--platform", "ios", "--only", "layer-import")
        self.assertEqual(code, 1, out)
        self.assertIn("Storage.swift:1:layer-import", out)

    def test_an_innocent_filename_cannot_hide_storage_in_a_screen_target(self):
        screen = "Sources/Display/First.swift"
        helper = "Sources/Display/Internal/Other.swift"
        self.repo.write(screen, "struct Home: SwiftUI.View {}\n")
        self.repo.commit("screen")
        self.repo.write(helper, "import GRDB\n")
        sh(self.repo.path, "git", "add", helper)
        self.repo.write(screen, "struct Home {}\n")
        for mode in ("--staged", "--preflight"):
            code, out = self.repo.run(mode, "--platform", "macos", "--only", "layer-import")
            self.assertEqual(code, 1, out)
            self.assertIn(helper + ":1:layer-import", out)
            self.assertIn(screen, out)
        self.assertEqual(self.repo.run("--tree", "--platform", "macos", "--only", "layer-import")[0], 0)

    def test_new_screen_checks_its_existing_siblings_in_the_commit(self):
        self.repo.write("Sources/Mixed/Old.swift", "import SwiftData\n")
        base = self.repo.commit("storage")
        self.repo.write("Sources/Mixed/New.swift", "struct Detail: View {}\n")
        head = self.repo.commit("mix concerns")
        self.repo.write("Sources/Mixed/Old.swift", "")
        code, out = self.repo.run(base, head, "--platform", "ios", "--only", "layer-import")
        self.assertEqual(code, 1, out)
        self.assertIn("Old.swift:1:layer-import", out)

    def test_only_declared_targets_can_use_storage_and_their_handles_stay_internal(self):
        self.repo.write(".coast-eng-standards/module-kinds.json", {"version": 2, "storage": ["Archive"]})
        self.repo.write("Sources/Other/Processing.swift", "import SwiftData\n")
        self.repo.write("Sources/Archive/Store.swift",
                        "import SwiftData\npackage let context: ModelContext\n"
                        "public typealias StoredID = PersistentIdentifier\n"
                        "public func open() -> DatabaseQueue { fatalError() }\n")
        self.repo.write("Sources/Archive/Leak.swift", "@_exported import GRDB\n")
        code, out = self.repo.run("--tree", "--platform", "ios", "--only", "layer-import")
        self.assertEqual(1, code, out)
        self.assertIn("Processing.swift:1:layer-import", out)
        self.assertNotIn("Store.swift:1:layer-import", out)
        for number in (2, 3, 4):
            self.assertIn(f"Store.swift:{number}:layer-import", out)
        self.assertIn("Leak.swift:1:layer-import", out)


class GlobAndClassTests(unittest.TestCase):
    def test_glob_semantics_match_coast(self):
        self.assertTrue(cr.glob_matches("docs/**", "docs"))
        self.assertTrue(cr.glob_matches("docs/**", "docs/a/b.md"))
        self.assertTrue(cr.glob_matches("**/*.xcstrings", "Localizable.xcstrings"))
        self.assertTrue(cr.glob_matches("**/*.xcstrings", "Modules/Strings/Localizable.xcstrings"))
        self.assertFalse(cr.glob_matches("*.xcodeproj/**", "ios/App.xcodeproj/project.pbxproj"))
        self.assertTrue(cr.glob_matches("Modules/Shared/Sources/Theme/Theme.swift", "modules/shared/sources/theme/theme.swift"))
        self.assertFalse(cr.glob_matches("src/*.ts", "src/a/b.ts"))

    def test_classification_is_ordered_first_match(self):
        signatures, paths = cr.load_tables("ios")
        self.assertEqual(paths.classify(".github/workflows/gates.yml"), "governing")
        self.assertEqual(paths.classify("docs/domain-rules.md"), "governing")
        self.assertEqual(paths.classify("docs/diagrams/system.md"), "generated")
        self.assertEqual(paths.classify("docs/plan.md"), "docs")
        self.assertEqual(paths.classify("Modules/Shared/Sources/Theme/Theme.swift"), "theme")
        self.assertEqual(paths.classify("Modules/Strings/Localizable.xcstrings"), "strings")
        self.assertEqual(paths.classify("Tests/AppTests/AppTests.swift"), "tests")
        self.assertEqual(paths.classify("Modules/Home/Sources/HomeView.swift"), "ui")
        self.assertEqual(paths.classify("Modules/Home/Sources/HomeModel.swift"), "source")

    def test_unknown_platform_refuses(self):
        with self.assertRaises(SystemExit):
            cr.load_tables("tvos")
        with self.assertRaises(SystemExit):
            cr.load_tables(None)


class DiffModeTests(unittest.TestCase):
    def setUp(self):
        self.repo = Repo()
        self.addCleanup(self.repo.cleanup)
        self.base = sh(self.repo.path, "git", "rev-parse", "HEAD")

    def test_a_hatch_on_an_added_line_fails_in_the_line_format(self):
        self.repo.write("Sources/App/StatusPanel.swift", "import SwiftUI\n" + SCRIM)
        head = self.repo.commit("hatch")
        code, out = self.repo.run(self.base, head, "--platform", "ios")
        self.assertEqual(code, 1)
        self.assertIn("FAIL native-pattern Sources/App/StatusPanel.swift:2:scrim-modal: ", out)
        self.assertIn("[A-7]", out)
        self.assertTrue(out.strip().splitlines()[-1].startswith('{"result": "fail"'))

    def test_a_clean_change_passes(self):
        self.repo.write("Sources/App/StatusPanel.swift", "import SwiftUI\n" + CLEAN)
        head = self.repo.commit("clean")
        code, out = self.repo.run(self.base, head, "--platform", "ios")
        self.assertEqual(code, 0, out)
        self.assertIn("PASS rules", out)

    def test_a_legacy_hatch_nobody_touched_is_not_this_changes_fault(self):
        self.repo.write("Sources/App/Old.swift", SCRIM)
        base = self.repo.commit("legacy")
        self.repo.write("Sources/App/New.swift", CLEAN)
        head = self.repo.commit("new")
        code, _ = self.repo.run(base, head, "--platform", "ios")
        self.assertEqual(code, 0)

    def test_tests_are_exempt(self):
        self.repo.write("Tests/AppTests/ScrimTests.swift", SCRIM)
        head = self.repo.commit("test")
        code, _ = self.repo.run(self.base, head, "--platform", "ios")
        self.assertEqual(code, 0)

    def test_a_governance_only_diff_passes(self):
        self.repo.write(".github/workflows/gates.yml", "name: gates\n")
        head = self.repo.commit("gates")
        code, out = self.repo.run(self.base, head, "--platform", "ios")
        self.assertEqual(code, 0)
        self.assertIn("governance-only", out)

    def test_a_plan_approved_deviation_covers_the_hatch(self):
        self.repo.write("Sources/App/StatusPanel.swift", SCRIM)
        self.repo.write("plans/F-1/proof.json", proof([{"file": "Sources/App/StatusPanel.swift", "signatures": ["scrim-modal"]}]))
        head = self.repo.commit("approved")
        code, _ = self.repo.run(self.base, head, "--platform", "ios")
        self.assertEqual(code, 0)

    def test_an_approval_for_another_signature_or_file_does_not_cover_it(self):
        self.repo.write("Sources/App/StatusPanel.swift", SCRIM)
        self.repo.write("plans/F-1/proof.json", proof([{"file": "Sources/App/Other.swift", "signatures": ["scrim-modal"]}]))
        head = self.repo.commit("wrong file")
        self.assertEqual(self.repo.run(self.base, head, "--platform", "ios")[0], 1)
        self.repo.write("plans/F-1/proof.json", proof([{"file": "Sources/App/**", "signatures": ["custom-tab-bar"]}]))
        head = self.repo.commit("wrong signature")
        self.assertEqual(self.repo.run(self.base, head, "--platform", "ios")[0], 1)
        self.repo.write("plans/F-1/proof.json", proof([{"file": "Sources/App/**", "signatures": ["scrim-modal"]}]))
        head = self.repo.commit("glob covers")
        self.assertEqual(self.repo.run(self.base, head, "--platform", "ios")[0], 0)

    def test_a_governed_exception_covers_the_hatch(self):
        self.repo.write("Sources/App/StatusPanel.swift", SCRIM)
        self.repo.write(".coast-eng-standards/rules-exceptions.json", {"exceptions": [
            {"id": "scrim-modal", "path": "Sources/App/StatusPanel.swift", "reason": "legacy", "who": "Pat Lee", "when": "2026-09-04"}]})
        head = self.repo.commit("excepted")
        self.assertEqual(self.repo.run(self.base, head, "--platform", "ios")[0], 0)

    def test_a_paired_signature_needs_both_halves(self):
        self.repo.write("Sources/App/Search.swift", 'Image(systemName: "magnifyingglass")\n')
        head = self.repo.commit("icon only")
        self.assertEqual(self.repo.run(self.base, head, "--platform", "ios")[0], 0)
        self.repo.write("Sources/App/Search.swift", 'Image(systemName: "magnifyingglass")\nTextField(Copy.search, text: $q)\n')
        head = self.repo.commit("both")
        code, out = self.repo.run(self.base, head, "--platform", "ios")
        self.assertEqual(code, 1)
        self.assertIn(":hand-rolled-search-field:", out)

    def test_a_hatch_split_across_chained_lines_is_still_the_hatch(self):
        self.repo.write("Sources/App/StatusPanel.swift", "Color.black\n    .opacity(0.4)\n")
        head = self.repo.commit("split")
        code, out = self.repo.run(self.base, head, "--platform", "ios")
        self.assertEqual(code, 1)
        self.assertIn("StatusPanel.swift:1:scrim-modal", out)

    def test_worktree_head_sees_tracked_changes_and_untracked_files(self):
        self.repo.write("Sources/App/Untracked.swift", SCRIM)
        code, out = self.repo.run(self.base, "WORKTREE", "--platform", "ios")
        self.assertEqual(code, 1)
        self.assertIn("Untracked.swift:1:scrim-modal", out)
        os.remove(os.path.join(self.repo.path, "Sources/App/Untracked.swift"))
        self.repo.write("Sources/App/App.swift", "import SwiftUI\n@main struct App {}\n" + SCRIM)
        code, out = self.repo.run(self.base, "WORKTREE", "--platform", "ios")
        self.assertEqual(code, 1)
        self.assertIn("App.swift:3:scrim-modal", out)

    def test_staged_mode_scans_the_index_only(self):
        self.repo.write("Sources/App/Staged.swift", SCRIM)
        sh(self.repo.path, "git", "add", "Sources/App/Staged.swift")
        self.repo.write("Sources/App/Unstaged.swift", SCRIM)
        code, out = self.repo.run("--staged", "--platform", "ios")
        self.assertEqual(code, 1)
        self.assertIn("Staged.swift:1:scrim-modal", out)
        self.assertNotIn("Unstaged.swift", out)

    def test_files_mode_reads_whole_files(self):
        self.repo.write("Sources/App/One.swift", "import SwiftUI\n\n" + SCRIM)
        code, out = self.repo.run("--files", "Sources/App/One.swift", "--platform", "ios")
        self.assertEqual(code, 1)
        self.assertIn("One.swift:3:scrim-modal", out)

    def test_exactly_one_mode(self):
        self.assertEqual(self.repo.run("--platform", "ios")[0], 2)
        self.assertEqual(self.repo.run(self.base, "--platform", "ios")[0], 2)
        self.assertEqual(self.repo.run("--tree", "--staged", "--platform", "ios")[0], 2)


class TreeRatchetAndAdvisoryTests(unittest.TestCase):
    """The severities the folded tables don't use yet, proven through a private table."""

    def setUp(self):
        self.repo = Repo()
        self.addCleanup(self.repo.cleanup)
        self.original = (cr.SIGNATURES_FILE, cr.PATHS_FILE)
        self.repo.write("tables/rules_signatures.json", {"signatures": [
            {"id": "inline-comment", "rule": "02", "severity": "ratchet", "scope": "added", "applies_to": ["source", "ui"], "excludes": ["tests"],
             "words": "an inline comment", "platforms": {"ios": {"pattern": r"^\s*//(?!/)"}}},
            {"id": "type-size", "rule": "A-3", "severity": "advisory", "scope": "added", "applies_to": ["source", "ui"],
             "words": "a huge type", "platforms": {"ios": {"pattern": r"\bclass\s+Huge\b"}}},
            {"id": "second-theme-file", "rule": "DRY-2", "severity": "block", "scope": "tree", "applies_to": ["source", "ui"],
             "words": "a second theme file", "platforms": {"ios": {"files": ["**/*Theme.swift"], "pattern": r"struct \w*Theme\b"}}},
        ]})
        with open(cr.PATHS_FILE, encoding="utf-8") as handle:
            ios_paths = json.load(handle)["platforms"]["ios"]
        self.repo.write("tables/paths.json", {"platforms": {"ios": ios_paths}})
        cr.SIGNATURES_FILE = os.path.join(self.repo.path, "tables/rules_signatures.json")
        cr.PATHS_FILE = os.path.join(self.repo.path, "tables/paths.json")
        self.addCleanup(self.restore)

    def restore(self):
        cr.SIGNATURES_FILE, cr.PATHS_FILE = self.original

    def baseline(self, count, deadline="2026-12-03"):
        self.repo.write(".coast-eng-standards/ratchet-baseline.json", {"baselines": [
            {"id": "inline-comment", "count": count, "deadline": deadline, "written": "2026-09-04", "by": "adopt.py", "moves": []}]})

    def test_ratchet_equal_passes_rise_and_fall_fail_and_the_deadline_flips_it(self):
        self.repo.write("Sources/App/A.swift", "// one\n// two\nlet a = 1\n")
        self.baseline(2)
        self.repo.commit("two comments")
        code, out = self.repo.run("--tree", "--platform", "ios", "--today", "2026-09-04")
        self.assertEqual(code, 0, out)
        self.assertIn("OK ratchet inline-comment: 2 in the tree, equal to the baseline; deadline 2026-12-03", out)
        self.repo.write("Sources/App/B.swift", "// three\n")
        self.repo.commit("a third")
        code, out = self.repo.run("--tree", "--platform", "ios", "--today", "2026-09-04")
        self.assertEqual(code, 1)
        self.assertIn("FAIL ratchet inline-comment: 3 in the tree, above the baseline of 2", out)
        self.assertIn("FAIL ratchet Sources/App/B.swift:1:inline-comment:", out)
        self.baseline(5)
        self.repo.commit("stale baseline")
        code, out = self.repo.run("--tree", "--platform", "ios", "--today", "2026-09-04")
        self.assertEqual(code, 1)
        self.assertIn("below the baseline of 5 — lower the baseline to 3 in the same commit: run adopt.py <project> --lower-baselines", out)
        self.baseline(3)
        self.repo.commit("baseline 3")
        code, out = self.repo.run("--tree", "--platform", "ios", "--today", "2026-12-04")
        self.assertEqual(code, 1)
        self.assertIn("the baseline deadline 2026-12-03 has passed — this check is now blocking", out)

    def test_staged_and_files_modes_leave_the_ratchets_to_the_push(self):
        # Two ratchet hits in the tree and no baseline: --tree refuses, but a commit-time or
        # editor-time scan judges only the lines and files it was given.
        self.repo.write("Sources/App/A.swift", "// one\nlet a = 1\n")
        self.repo.write("Sources/App/B.swift", "// two\nlet b = 2\n")
        sh(self.repo.path, "git", "add", "-A")
        code, out = self.repo.run("--tree", "--platform", "ios")
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL ratchet inline-comment", out)
        code, out = self.repo.run("--staged", "--platform", "ios")
        self.assertNotIn("ratchet", out)
        code, out = self.repo.run("--files", "Sources/App/A.swift", "--platform", "ios")
        self.assertNotIn("ratchet", out)

    def test_a_ratchet_with_no_baseline_entry_allows_nothing(self):
        self.repo.write("Sources/App/A.swift", "// one\n")
        self.repo.commit("one comment")
        code, out = self.repo.run("--tree", "--platform", "ios")
        self.assertEqual(code, 1)
        self.assertIn("above the baseline of 0", out)

    def test_advisory_prints_and_never_fails(self):
        base = sh(self.repo.path, "git", "rev-parse", "HEAD")
        self.repo.write("Sources/App/Huge.swift", "class Huge {}\n")
        head = self.repo.commit("huge")
        code, out = self.repo.run(base, head, "--platform", "ios")
        self.assertEqual(code, 0, out)
        self.assertIn("ADVISORY rules Sources/App/Huge.swift:1:type-size: a huge type [A-3]", out)

    def test_a_tree_scope_block_signature_fails_wherever_it_sits(self):
        self.repo.write("Modules/Shared/Sources/Theme/Theme.swift", "struct Theme {}\n")
        self.repo.write("Modules/Home/Sources/DarkTheme.swift", "struct DarkTheme {}\n")
        self.repo.commit("two themes")
        code, out = self.repo.run("--tree", "--platform", "ios")
        self.assertEqual(code, 1)
        self.assertIn("FAIL rules Modules/Home/Sources/DarkTheme.swift:1:second-theme-file: a second theme file [DRY-2]", out)
        self.assertNotIn("Theme/Theme.swift", out, "the bound theme file is the one home, not a second file")


class SecondThemeFileWebTests(unittest.TestCase):
    """The shipped signature on the web platform: a theme-named file needs styling content."""

    def setUp(self):
        self.repo = Repo()
        self.addCleanup(self.repo.cleanup)
        self.repo.write("package.json", '{"name": "x"}\n')

    def hits(self):
        self.repo.commit("files")
        code, out = self.repo.run("--tree", "--platform", "web")
        return [line for line in out.splitlines() if ":second-theme-file:" in line]

    def test_a_tokens_module_with_no_styling_is_not_a_theme_file(self):
        self.repo.write("src/lib/tokens.ts", "import { createHmac } from 'crypto'\nexport function signToken(id: string) { return createHmac('sha256', 'k').update(id).digest('hex') }\n")
        self.assertEqual(self.hits(), [])

    def test_a_tokens_file_holding_styling_is_a_second_theme_file(self):
        self.repo.write("src/lib/tokens.ts", "export const brand = '#0a84ff'\n")
        self.assertEqual(len(self.hits()), 1)


class WaveOneThroughTheRunnerTests(unittest.TestCase):
    def setUp(self):
        self.repo = Repo()
        self.addCleanup(self.repo.cleanup)
        self.base = sh(self.repo.path, "git", "rev-parse", "HEAD")

    def test_a_literal_in_a_view_fails_and_the_same_words_in_a_model_do_not(self):
        self.repo.write("Sources/App/Views/HomeView.swift", 'import SwiftUI\nstruct HomeView: View { var body: some View { Text("Save your changes now") } }\n')
        self.repo.write("Sources/App/Prompts.swift", 'let prompt = "Write a plan for the feature below."\n')
        head = self.repo.commit("copy")
        code, out = self.repo.run(self.base, head, "--platform", "ios")
        self.assertEqual(code, 1)
        self.assertIn("FAIL rules Sources/App/Views/HomeView.swift:2:ui-string-literal: ", out)
        self.assertIn("[L-1]", out)
        self.assertNotIn("Prompts.swift", out)

    def test_only_the_added_lines_of_a_view_count(self):
        self.repo.write("Sources/App/Views/HomeView.swift", 'import SwiftUI\nstruct HomeView: View { var body: some View { Text("Old words nobody touched") } }\n')
        base = self.repo.commit("legacy")
        self.repo.write("Sources/App/Views/HomeView.swift", 'import SwiftUI\nimport Foundation\nstruct HomeView: View { var body: some View { Text("Old words nobody touched") } }\n')
        head = self.repo.commit("import only")
        self.assertEqual(self.repo.run(base, head, "--platform", "ios")[0], 0)

    def test_the_theme_file_may_hold_colours_and_a_project_override_moves_it(self):
        self.repo.write("Modules/Shared/Sources/Theme/Theme.swift", "enum Theme { static let accent = Color(red: 0.2, green: 0.4, blue: 0.9) }\n")
        head = self.repo.commit("theme")
        self.assertEqual(self.repo.run(self.base, head, "--platform", "ios")[0], 0)
        self.repo.write("App/DesignSystem/Theme.swift", "enum Theme { static let accent = Color(red: 0.2, green: 0.4, blue: 0.9) }\n")
        head = self.repo.commit("theme elsewhere")
        code, out = self.repo.run(self.base, head, "--platform", "ios")
        self.assertEqual(code, 1)
        self.assertIn("styling-literal", out)
        os.remove(os.path.join(self.repo.path, "Modules/Shared/Sources/Theme/Theme.swift"))  # or it is the second theme file
        self.repo.write(".coast-eng-standards/paths.json", {"classes": {"theme": ["App/DesignSystem/Theme.swift"]}})
        head = self.repo.commit("override")
        code, out = self.repo.run(self.base, head, "--platform", "ios")
        self.assertEqual(code, 0, out)

    def test_a_second_theme_file_fails_once_per_file_on_the_tree(self):
        self.repo.write("Modules/Shared/Sources/Theme/Theme.swift", "enum Theme {}\n")
        self.repo.write("Modules/Home/Sources/HomeTheme.swift", "enum HomeTheme {\n  static let a = 1\n  static let b = 2\n}\n")
        self.repo.commit("two")
        code, out = self.repo.run("--tree", "--platform", "ios")
        self.assertEqual(code, 1)
        self.assertEqual(sum(1 for line in out.splitlines() if line.startswith("FAIL rules") and ":second-theme-file:" in line), 1)

    def test_a_secret_file_fails_and_its_example_does_not(self):
        self.repo.write(".env", "ANTHROPIC_API_KEY=sk-ant-not-really\n")
        self.repo.write(".env.example", "ANTHROPIC_API_KEY=\n")
        head = self.repo.commit("env")
        code, out = self.repo.run(self.base, head, "--platform", "ios")
        self.assertEqual(code, 1)
        self.assertIn("FAIL secret-literal .env:1:secret-file:", out)
        self.assertNotIn(".env.example", out)

    def test_a_secret_literal_fails_in_any_file_including_tests(self):
        self.repo.write("Tests/AppTests/KeyTests.swift", 'let k = "sk-ant-api03-abcdefghijklmnopqrstuvwxyz0123456789"\n')
        head = self.repo.commit("leak")
        code, out = self.repo.run(self.base, head, "--platform", "ios")
        self.assertEqual(code, 1)
        self.assertIn(":secret-literal:", out)


class BuiltinSeverityTests(unittest.TestCase):
    """Run the project config through the real scanner and inspect both the exit and the diagnosis."""

    def setUp(self):
        self.repo = Repo()
        self.addCleanup(self.repo.cleanup)
        self.repo.write("src/modules/store/index.ts", "export const store = 1;\n")
        self.repo.write("src/modules/store/private.ts", "export const value = 1;\n")
        self.repo.write("src/app/page.tsx", 'import "../modules/store/private";\n')
        self.repo.write("src/components/Unused.tsx", "export function Unused() { return null; }\n")
        self.repo.commit("a private import and an unused component")

    def configure(self, severity):
        self.repo.write(".coast-eng-standards/config.json", {"rules": {"severity": severity}})

    def scan(self, only, *args):
        return self.repo.run("--platform", "web", "--only", only, "--today", "2026-12-01", *args)

    def test_tree_builtins_honour_advisory_without_losing_the_diagnosis(self):
        checks = "import-matrix,unreached-view"
        code, out = self.scan(checks, "--tree")
        self.assertEqual(code, 1, out)
        self.configure({"import-matrix": "advisory", "unreached-view": "advisory"})
        code, out = self.scan(checks, "--tree")
        self.assertEqual(code, 0, out)
        self.assertIn("ADVISORY import-matrix src/app/page.tsx:0:import-matrix:", out)
        self.assertIn("[front-door]", out)
        self.assertIn("ADVISORY rules src/components/Unused.tsx:1:unreached-view:", out)
        self.assertNotIn("FAIL ", out)

    def test_tree_builtin_ratchet_keeps_the_deadline_and_requires_a_lower_count(self):
        self.configure({"import-matrix": "ratchet"})
        self.repo.write(".coast-eng-standards/ratchet-baseline.json", {"baselines": [
            {"id": "import-matrix", "count": 1, "deadline": "2026-12-02"}]})
        code, out = self.scan("import-matrix", "--tree")
        self.assertEqual(code, 0, out)
        self.assertIn("OK ratchet import-matrix: 1 in the tree", out)
        code, out = self.scan("import-matrix", "--tree", "--today", "2026-12-03")
        self.assertEqual(code, 1, out)
        self.assertIn("deadline 2026-12-02 has passed", out)
        self.assertIn("[front-door]", out)
        self.repo.write("src/app/page.tsx", 'import "../modules/store";\n')
        code, out = self.scan("import-matrix", "--tree")
        self.assertEqual(code, 1, out)
        self.assertIn("lower the baseline to 0", out)

    def test_added_builtin_lowered_to_ratchet_still_runs_on_the_whole_tree(self):
        self.configure({"plaintext-http": "ratchet"})
        path = "src/app/urls.ts"
        self.repo.write(path, 'export const endpoint = "http://service.invalid";\n')
        code, out = self.scan("plaintext-http", "--files", path)
        self.assertEqual(code, 0, out)
        self.assertNotIn("OK ratchet", out)
        code, out = self.scan("plaintext-http", "--tree")
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL ratchet plaintext-http: 1 in the tree", out)
        self.assertIn("FAIL ratchet src/app/urls.ts:1:plaintext-http:", out)


class ImportMatrixTests(unittest.TestCase):
    """The module check (import_matrix.py): front doors, implementations, cycles, the app as the
    composition root and shared modules, judged by one model on every platform."""

    def repo(self):
        repo = Repo()
        self.addCleanup(repo.cleanup)
        return repo

    def failures(self, repo, platform):
        cwd = os.getcwd()
        os.chdir(repo.path)
        try:
            return im.failures_for(platform)
        finally:
            os.chdir(cwd)

    def lines(self, out):
        return [line for line in out.split("\n") if line.startswith("FAIL import-matrix")]

    # ---- Swift

    def test_swift_nested_source_folders_keep_their_explicit_package_target(self):
        repo = self.repo()
        repo.write("Package.swift", 'let targets = [.target(name: "Shared", path: "Modules/Shared/Sources")]\n')
        repo.write("Modules/Shared/Sources/Theme/Colors.swift", "import Home\n")
        repo.write("Modules/Home/Sources/Home.swift", "struct Home {}\n")
        repo.write("Modules/Package/Package.swift", "// swift-tools-version:6.0\n")
        repo.write("Modules/Package/Sources/Shopping/Cart.swift", "import App\n")
        repo.write("Sources/App/Root.swift", "struct App {}\n")
        repo.commit("an explicit target and a conventional local package")
        failures, _, _ = self.failures(repo, "macos")
        self.assertEqual(sorted(words.split(" — ")[0] for _, words in failures),
                         ["Shared (shared) imports Home", "Shopping imports App, the app"])

    def test_swift_an_implementation_is_imported_only_by_the_app(self):
        repo = self.repo()
        repo.write("Sources/ProfileInterface/Profile.swift", "public protocol ProfileService {}\n")
        repo.write("Sources/Profile/ProfileServiceLive.swift", "import ProfileInterface\nstruct Live {}\n")
        repo.write("Sources/Home/HomeView.swift", "import ProfileInterface\nimport Profile\nstruct HomeView {}\n")
        repo.write("Sources/Search/SearchView.swift", "import Home\nstruct SearchView {}\n")   # no interface: Home's public API is its door
        repo.write("Sources/App/Wiring.swift", "import Profile\nimport Home\n")
        repo.write("Sources/DesignSystem/Tokens.swift", "import Home\n")
        repo.commit("modules")
        code, out = repo.run("--tree", "--platform", "ios")
        self.assertEqual(code, 1)
        self.assertEqual(sorted(self.lines(out)), [
            "FAIL import-matrix Sources/DesignSystem/Tokens.swift:0:import-matrix: DesignSystem (shared) imports Home — a shared module never depends on a feature module or the app [shared-never-depends-on-features] [A-2]",
            "FAIL import-matrix Sources/Home/HomeView.swift:0:import-matrix: Home imports Profile, an implementation — depend on its interface, ProfileInterface; only the app wires implementations in [implementation-never-imports-implementation] [A-2]",
        ], out)

    def test_swift_an_xcode_app_project_and_its_local_packages_are_seen(self):
        repo = self.repo()
        repo.write("MyApp.xcodeproj/project.pbxproj", "// !$*UTF8*$!\n")
        repo.write("MyApp/MyAppApp.swift", "import SwiftUI\nimport Journal\n@main struct MyAppApp {}\n")
        repo.write("MyAppTests/Tests.swift", "import Journal\n")
        repo.write("Packages/Features/Package.swift", "// swift-tools-version:6.0\n")
        repo.write("Packages/Features/Sources/Journal/Journal.swift", "import MyApp\npublic struct Journal {}\n")
        repo.write("Packages/Features/Tests/JournalTests/T.swift", "import MyApp\n")
        repo.commit("an app project with a local package")
        failures, layout, judged = self.failures(repo, "ios")
        self.assertTrue(judged)
        self.assertEqual(failures, [("Packages/Features/Sources/Journal/Journal.swift",
                                     "Journal imports MyApp, the app — nothing imports the app; it is where modules are "
                                     "connected [app-is-the-composition-root]")])

    def test_swift_an_xcodegen_project_names_its_app_and_framework_targets(self):
        repo = self.repo()
        repo.write("project.yml", "name: Notes\ntargets:\n  Notes:\n    type: application\n    sources: [Notes]\n"
                                  "  Journal:\n    type: framework\n    sources: [Journal]\n  NotesTests:\n    type: bundle.unit-test\n")
        repo.write("Notes/NotesApp.swift", "import Journal\n@main struct NotesApp {}\n")
        repo.write("Journal/Journal.swift", "import Notes\npublic struct Journal {}\n")
        repo.commit("an XcodeGen project")
        failures, _, judged = self.failures(repo, "ios")
        self.assertTrue(judged, "the framework target is a module")
        self.assertEqual([words.split(" — ")[0] for _, words in failures], ["Journal imports Notes, the app"])

    # ---- Android, judged by the same model

    def test_android_api_impl_pairs_are_judged_by_the_same_model(self):
        repo = self.repo()
        repo.write("feature/profile/api/src/main/kotlin/com/x/profile/ProfileRepository.kt",
                   "package com.x.profile\ninterface ProfileRepository\n")
        repo.write("feature/profile/impl/src/main/kotlin/com/x/profile/impl/ProfileRepositoryImpl.kt",
                   "package com.x.profile.impl\nimport com.x.profile.ProfileRepository\nclass ProfileRepositoryImpl : ProfileRepository\n")
        repo.write("feature/home/impl/src/main/kotlin/com/x/home/HomeViewModel.kt",
                   "package com.x.home\nimport com.x.profile.ProfileRepository\nimport com.x.profile.impl.ProfileRepositoryImpl\nclass HomeViewModel\n")
        repo.write("app/src/main/kotlin/com/x/app/Wiring.kt",
                   "package com.x.app\nimport com.x.profile.impl.ProfileRepositoryImpl\nimport com.x.home.HomeViewModel\n")
        repo.write("core/designsystem/src/main/kotlin/com/x/designsystem/Theme.kt",
                   "package com.x.designsystem\nimport com.x.home.HomeViewModel\nobject Theme\n")
        repo.commit("gradle modules")
        failures, layout, judged = self.failures(repo, "android")
        self.assertEqual(layout, "gradle")
        self.assertEqual(sorted(path for path, _ in failures), [
            "core/designsystem/src/main/kotlin/com/x/designsystem/Theme.kt",
            "feature/home/impl/src/main/kotlin/com/x/home/HomeViewModel.kt"])
        words = dict(failures)
        self.assertIn("feature/home/impl imports feature/profile/impl, an implementation — depend on its interface, "
                      "feature/profile/api", words["feature/home/impl/src/main/kotlin/com/x/home/HomeViewModel.kt"])
        self.assertIn("core/designsystem (shared) imports feature/home/impl",
                      words["core/designsystem/src/main/kotlin/com/x/designsystem/Theme.kt"])

    # ---- Web

    def web(self):
        repo = self.repo()
        repo.write("package.json", {"name": "portal"})
        repo.write("tsconfig.base.json", {"compilerOptions": {"baseUrl": ".", "paths": {"@/*": ["src/*"], "~billing": ["src/modules/billing/index.ts"]}}})
        repo.write("tsconfig.json", '{\n  // an alias table inherited from the base\n  "extends": "./tsconfig.base.json",\n}\n')
        repo.write("src/modules/billing/index.ts", 'export { bill } from "./internal/bill";\n')
        repo.write("src/modules/billing/server.ts", 'import "server-only";\nexport { charge } from "./internal/charge";\n')
        repo.write("src/modules/billing/internal/bill.ts", "export const bill = 1;\n")
        repo.write("src/modules/billing/internal/charge.ts", "export const charge = 1;\n")
        repo.write("src/modules/orders/index.ts", "export const order = 1;\n")
        repo.write("src/components/ui/button.tsx", "export const Button = 1;\n")
        return repo

    def test_web_resolves_aliases_and_relative_imports_and_holds_the_front_door(self):
        repo = self.web()
        repo.write("src/app/billing/page.tsx", 'import { bill } from "@/modules/billing";\nimport { charge } from "@/modules/billing/server";\n'
                   'import { Button } from "@/components/ui/button";\nimport { x } from "~billing";\n')
        repo.write("src/modules/orders/flow.ts", 'import { bill } from "@/modules/billing/internal/bill";\n'
                   'import { charge } from "../billing/internal/charge.js";\nconst lazy = () => import("@/modules/billing");\n')
        repo.write("src/modules/orders/page.test.ts", 'import { bill } from "@/modules/billing/internal/bill";\n')
        repo.commit("web modules")
        code, out = repo.run("--tree", "--platform", "web")
        self.assertEqual(code, 1)
        self.assertEqual(self.lines(out), [
            "FAIL import-matrix src/modules/orders/flow.ts:0:import-matrix: src/modules/orders imports src/modules/billing/internal/bill.ts from inside src/modules/billing — come in through its front door (src/modules/billing/index.ts, src/modules/billing/server.ts) [front-door] [A-2]",
            "FAIL import-matrix src/modules/orders/flow.ts:0:import-matrix: src/modules/orders imports src/modules/billing/internal/charge.ts from inside src/modules/billing — come in through its front door (src/modules/billing/index.ts, src/modules/billing/server.ts) [front-door] [A-2]",
        ], out)

    def test_web_resolves_the_same_alias_precedence_as_routes_and_keeps_type_edges(self):
        repo = self.web()
        repo.write("tsconfig.json", {"compilerOptions": {"paths": {
            "~/*": ["src/*"], "~/store/*": ["src/modules/billing/internal/*"],
            "~/store/public": ["src/modules/billing/index.ts"]}}})
        repo.write("src/store/bill.ts", "export const value = 1;\n")
        repo.write("src/modules/billing/internal/public.ts", "export const other = 1;\n")
        repo.write("src/modules/orders/index.ts", 'import "~/store/public";\nimport type { value } from "~/store/bill";\n')
        failures, _, _ = self.failures(repo, "web")
        self.assertEqual(len(failures), 1, failures)
        self.assertIn("billing/internal/bill.ts", failures[0][1])

    def test_next_server_entries_need_a_side_effect_import_even_in_shared_modules(self):
        repo = self.web()
        repo.write("package.json", {"dependencies": {"next": "16"}})
        repo.write("src/modules/core/server.ts", '/*\nimport "server-only";\n*/\nexport const x = 1;\n')
        repo.write("src/modules/orders/server.ts", 'import type { Guard } from "server-only";\n')
        repo.write("src/modules/orders/lib/server.ts", 'export const internal = 1;\n')
        repo.write("src/modules/billing/index.server.ts", 'import /* poison */ "server-only";\n')
        repo.write("src/app/page.tsx", 'import { Button } from "@/components/ui/button";\n')
        repo.commit("unguarded server entries")
        code, out = repo.run("--tree", "--platform", "web")
        self.assertEqual(code, 1, out)
        self.assertEqual([line.split()[2].split(":")[0] for line in self.lines(out)],
                         ["src/modules/core/server.ts", "src/modules/orders/server.ts"], out)
        for line in self.lines(out):
            self.assertIn('import "server-only"', line)
        self.assertEqual(self.failures(repo, "react-native")[0], [])
        repo.write("src/modules/core/server.ts", "import 'server-only'\n")
        repo.write("src/modules/orders/server.ts", "import\n'server-only'; export * from './lib/server';\n")
        self.assertEqual(self.failures(repo, "web")[0], [])
        repo.commit("guarded server entries")
        code, out = repo.run("--tree", "--platform", "web")
        self.assertEqual(code, 0, out)

    def test_next_detection_uses_the_owning_package(self):
        repo = self.web()
        repo.write("src/modules/orders/server.ts", 'export const order = 1;\n')
        repo.write("apps/site/package.json", {"devDependencies": {"next": "16"}})
        repo.write("apps/site/src/modules/shop/server.ts", 'const sample = `import "server-only";`;\n')
        repo.write("apps/tools/package.json", {"name": "tools"})
        repo.write("apps/tools/src/modules/tools/server.ts", "export const x = 1;\n")
        failures, _, _ = self.failures(repo, "web")
        self.assertEqual([path for path, _ in failures], ["apps/site/src/modules/shop/server.ts"])
        repo.write("apps/site/src/modules/shop/server.ts", 'import("server-only");\n')
        self.assertEqual(len(self.failures(repo, "web")[0]), 1)

    def test_typescript_reads_multiple_real_imports_but_skips_samples(self):
        text = ('/* import "sample"; */ import "./one"; import{type T}from"./types";\n'
                'export *\nfrom "./two"; const load = () => import( /* chunk */ "./three");\n'
                'const sample = "require(\'no\')"; // import("./comment")\n'
                'const example = `\nimport "./example";\n`; const x = require ("./four");\n')
        self.assertEqual(im.typescript_imports(text), ["./one", "./types", "./two", "./three", "./four"])
        self.assertEqual(im.typescript_imports(text, include_types=False), ["./one", "./two", "./three", "./four"])

    def test_web_finds_a_cycle_the_build_does_not_refuse(self):
        repo = self.web()
        repo.write("src/modules/billing/index.ts", 'import { order } from "@/modules/orders";\nexport const bill = 1;\n')
        repo.write("src/modules/orders/index.ts", 'import { refund } from "@/modules/refunds";\nexport const order = 1;\n')
        repo.write("src/modules/refunds/index.ts", 'import { bill } from "@/modules/billing";\nexport const refund = 1;\n')
        repo.commit("a three-module cycle")
        failures, _, _ = self.failures(repo, "web")
        self.assertEqual(failures, [("src/modules/billing/index.ts",
                                     "src/modules/billing → src/modules/orders → src/modules/refunds → src/modules/billing is a "
                                     "dependency cycle — break it with a lower shared module or an interface the app wires in [no-cycles]")])

    def test_web_shared_modules_and_the_app_hold_their_direction(self):
        repo = self.web()
        repo.write("src/components/ui/card.tsx", 'import { order } from "@/modules/orders";\n')
        repo.write("src/lib/format.ts", 'import { Page } from "@/app/page";\n')
        repo.write("src/app/page.tsx", 'import { order } from "@/modules/orders";\nimport { Button } from "@/components/ui/button";\nexport const Page = 1;\n')
        repo.write("src/modules/orders/index.ts", 'import { Button } from "@/components/ui/button";\nexport const order = 1;\n')
        repo.commit("direction")
        failures, _, _ = self.failures(repo, "web")
        self.assertEqual(sorted(failures), [
            ("src/components/ui/card.tsx", "src/components (shared) imports src/modules/orders — a shared module never depends on a feature module or the app [shared-never-depends-on-features]"),
            ("src/components/ui/card.tsx", "src/components → src/modules/orders → src/components is a dependency cycle — break it with a lower shared module or an interface the app wires in [no-cycles]"),
            ("src/lib/format.ts", "src/lib imports src/app, the app — nothing imports the app; it is where modules are connected [app-is-the-composition-root]"),
        ])

    def test_web_declared_kinds_name_module_folders(self):
        repo = self.web()
        repo.write("src/server/payments/index.ts", "export const pay = 1;\n")
        repo.write("src/server/payments/stripe.ts", "export const stripe = 1;\n")
        repo.write("src/modules/orders/index.ts", 'import { stripe } from "@/server/payments/stripe";\n')
        repo.commit("an undeclared folder is no module")
        self.assertEqual(self.failures(repo, "web")[0], [])
        repo.write(".coast-eng-standards/module-kinds.json", {"version": 2, "module": ["src/server/*"]})
        failures, _, _ = self.failures(repo, "web")
        self.assertEqual([words.split(" — ")[0] for _, words in failures],
                         ["src/modules/orders imports src/server/payments/stripe.ts from inside src/server/payments"])

    def test_web_shared_modules_keep_their_front_doors_and_direction(self):
        # MOD-3 and MOD-8 both apply. A kind override must never trade one check for the other.
        repo = self.web()
        repo.write(".coast-eng-standards/module-kinds.json", {"version": 2, "shared": ["src/adapters/*"]})
        roots = ("src/modules/core", "src/modules/ui", "src/modules/persistence", "src/adapters/storage")
        for root in roots:
            repo.write(root + "/index.ts", 'export { value } from "./private";\n')
            repo.write(root + "/server.ts", 'import "server-only";\nexport const read = () => 1;\n')
            repo.write(root + "/private.ts", "export const value = 1;\n")
            alias = root.replace("src/", "@/", 1)
            caller = "src/modules/orders/" + root.split("/")[-1] + ".ts"
            repo.write(caller, f'import {{ value }} from "{alias}";\nimport {{ read }} from "{alias}/server";\n')
        repo.write("src/app/page.tsx", 'import { Button } from "@/components/ui/button";\n')
        self.assertEqual(self.failures(repo, "web")[0], [])
        for root in roots:
            repo.write(root + "/leak.ts", 'import type { bill } from "@/modules/billing";\n')
        repo.write("src/app/deep.ts", 'import "@/modules/core/private";\nexport * from "@/modules/ui/private";\n'
                   'import "@/modules/persistence/private";\nconst lazy = import("@/adapters/storage/private");\n')
        failures, _, _ = self.failures(repo, "web")
        self.assertEqual(len(failures), 2 * len(roots), failures)
        self.assertCountEqual([path for path, words in failures if "[shared-never-depends-on-features]" in words],
                              [root + "/leak.ts" for root in roots])
        for root in roots:
            self.assertTrue(any(path == "src/app/deep.ts" and "[front-door]" in words
                                and root + "/private.ts" in words for path, words in failures), root)

    def inventory(self, repo):
        return json.loads(sh(repo.path, sys.executable, im.__file__, "--platform", "web", "--inventory"))

    def test_web_inventory_exposes_coverage_and_distinguishes_missing_and_unrestricted_entries(self):
        repo = self.web()
        repo.write("src/modules/core/private.ts", "export const hidden = 1;\n")
        repo.write("src/strings/label.ts", 'import "@/app/actions";\n')
        repo.write("src/app/actions.ts", "export const save = 1;\n")
        repo.write("src/elsewhere/unassigned.ts", "export const value = 1;\n")
        repo.write("src/elsewhere/helper.test.ts", "export const fixture = 1;\n")
        report = self.inventory(repo)
        self.assertTrue(report["judged"])
        self.assertEqual(report["unassigned"], ["src/elsewhere/unassigned.ts"])
        modules = report["modules"]
        self.assertEqual(modules["src/modules/core"], {
            "kind": "shared", "files": ["src/modules/core/private.ts"], "front_doors": []})
        self.assertIsNone(modules["src/components"]["front_doors"])
        self.assertEqual(modules["src/modules/billing"]["front_doors"],
                         ["src/modules/billing/index.ts", "src/modules/billing/server.ts"])
        failures, _, _ = self.failures(repo, "web")
        self.assertEqual([path for path, _ in failures], ["src/strings/label.ts"])
        self.assertIn("[app-is-the-composition-root]", failures[0][1])
        repo.write("src/modules/orders/flow.ts", 'import "../core/private";\n')
        self.assertIn("[front-door]", dict(self.failures(repo, "web")[0])["src/modules/orders/flow.ts"])

    def test_web_shared_only_project_remains_advisory_and_inventory_says_so(self):
        repo = self.repo()
        repo.write("src/app/page.ts", 'import "../modules/core/inner";\n')
        repo.write("src/modules/core/inner.ts", "export const n = 1;\n")
        self.assertEqual(self.failures(repo, "web"), ([], "node", False))
        self.assertFalse(self.inventory(repo)["judged"])

    def test_inventory_rejects_non_node_platforms_and_advisory_mode(self):
        repo = self.repo()
        for args in (["--platform", "python"], ["--platform", "web", "--advisory"]):
            result = subprocess.run([sys.executable, im.__file__, "--inventory", *args],
                                    cwd=repo.path, capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertIn("--inventory", result.stderr)
            self.assertEqual(result.stdout, "")

    def test_web_inventory_explains_which_edges_can_form_a_cycle(self):
        repo = self.web()
        left, right = "src/lib/invoices", "src/lib/payments"
        repo.write(left + "/index.ts", 'import "../payments";\n')
        repo.write(right + "/index.ts", 'import "../invoices";\n')
        self.assertEqual(self.inventory(repo)["modules"]["src/lib"]["files"],
                         [left + "/index.ts", right + "/index.ts"])
        self.assertEqual(self.failures(repo, "web")[0], [])
        repo.write(".coast-eng-standards/module-kinds.json", {"version": 2, "shared": ["src/lib/*"]})
        modules = self.inventory(repo)["modules"]
        for root in (left, right):
            self.assertEqual(modules[root]["front_doors"], [root + "/index.ts"])
        failures, _, _ = self.failures(repo, "web")
        self.assertEqual(len(failures), 1, failures)
        self.assertIn("[no-cycles]", failures[0][1])

    def test_shared_workspace_exports_are_public_on_web_and_react_native(self):
        repo = self.repo()
        repo.write("package.json", {"workspaces": ["packages/*"]})
        repo.write("packages/ui/package.json", {"name": "@acme/ui", "exports": {"./button": "./src/button.ts"}})
        repo.write("packages/ui/src/button.ts", 'export { Button } from "./private";\n')
        repo.write("packages/ui/src/private.ts", "export const Button = 1;\n")
        repo.write("packages/orders/package.json", {"name": "@acme/orders"})
        repo.write("packages/orders/index.ts", 'import "@acme/ui/button";\nimport "@acme/ui/src/private";\n')
        for platform in ("web", "react-native"):
            failures, _, _ = self.failures(repo, platform)
            self.assertEqual(len(failures), 1, failures)
            self.assertIn("packages/ui/src/private.ts", failures[0][1])
            self.assertIn("[front-door]", failures[0][1])

    # ---- React Native, Expo workspaces

    def test_react_native_workspace_packages_come_in_through_their_exports(self):
        repo = self.repo()
        repo.write("package.json", {"name": "mono", "workspaces": ["apps/*", "packages/*"]})
        repo.write("apps/mobile/package.json", {"name": "mobile"})
        repo.write("apps/mobile/app/index.tsx", 'import { Journal } from "@acme/journal";\nimport { x } from "@acme/journal/src/store";\n')
        repo.write("packages/journal/package.json", {"name": "@acme/journal", "exports": {".": "./src/index.ts", "./testing": "./src/testing.ts"}})
        repo.write("packages/journal/src/index.ts", "export const Journal = 1;\n")
        repo.write("packages/journal/src/store.ts", "export const x = 1;\n")
        repo.write("packages/journal/src/testing.ts", "export const fake = 1;\n")
        repo.write("packages/insights/package.json", {"name": "@acme/insights"})
        repo.write("packages/insights/src/index.ts", 'import { x } from "@acme/journal/src/store";\nimport { fake } from "@acme/journal/testing";\nimport { Journal } from "@acme/journal";\n')
        repo.commit("expo monorepo")
        failures, layout, judged = self.failures(repo, "react-native")
        self.assertTrue(judged)
        # The app wires modules in, but it too comes in through each module's front door.
        self.assertEqual([path for path, _ in failures], ["apps/mobile/app/index.tsx", "packages/insights/src/index.ts"])
        self.assertIn("apps/mobile/app imports packages/journal/src/store.ts from inside packages/journal", failures[0][1])
        self.assertIn("packages/insights imports packages/journal/src/store.ts from inside packages/journal", failures[1][1])

    # ---- Python

    def test_python_front_door_cycles_and_the_entry_point(self):
        repo = self.repo()
        for package in ("", "domain", "billing", "orders"):
            repo.write(f"src/shop/{package}/__init__.py".replace("//", "/"), "")
        repo.write("src/shop/billing/__init__.py", "from .service import bill\n__all__ = ['bill']\n")
        repo.write("src/shop/main.py", "from shop.billing import bill\nfrom shop.orders import place\nfrom . import settings\n")
        repo.write("src/shop/settings.py", "DB = 1\n")
        repo.write("src/shop/domain/models.py", "class User: pass\n")
        repo.write("src/shop/billing/service.py", "from ..domain.models import User\nfrom shop.orders import place\ndef bill(): pass\n")
        repo.write("src/shop/billing/_rates.py", "RATE = 1\n")
        repo.write("src/shop/orders/__init__.py", "from shop.billing.service import bill\nfrom shop.billing import _rates\nfrom shop import settings\ndef place(): pass\n")
        repo.write("src/shop/orders/broken.py", "this is not python (\n")
        repo.write("src/shop/tests/test_flow.py", "from shop.billing import service\n")
        repo.write("tests/test_all.py", "from shop.billing.service import bill\n")
        repo.commit("python project")
        code, out = repo.run("--tree", "--platform", "python")
        self.assertEqual(code, 1)
        self.assertEqual(self.lines(out), [
            "FAIL import-matrix src/shop/orders/__init__.py:0:import-matrix: orders imports billing.service from inside billing — come in through its front door, the package billing itself (its __init__ and __all__); a submodule or an _underscore name is internal [front-door] [ARCH-2]",
            "FAIL import-matrix src/shop/orders/__init__.py:0:import-matrix: orders imports shop, the app — nothing imports the app; it is where modules are connected [app-is-the-composition-root] [ARCH-2]",
            "FAIL import-matrix src/shop/billing/service.py:0:import-matrix: billing → orders → billing is a dependency cycle — break it with a lower shared module or an interface the app wires in [no-cycles] [ARCH-2]",
        ], out)

    def test_python_packages_side_by_side_are_each_a_module(self):
        for prefix in ("src/", ""):
            repo = self.repo()
            for package in ("domain", "billing", "reporting"):
                repo.write(f"{prefix}{package}/__init__.py", "")
            repo.write(f"{prefix}domain/money.py", "def cents(): return 1\n")
            repo.write(f"{prefix}billing/invoice.py", "from domain.money import cents\n")
            repo.write(f"{prefix}reporting/summary.py", f"from {'src.' if prefix else ''}billing.invoice import total\nfrom billing import total\n")
            repo.commit("side by side")
            code, out = repo.run("--tree", "--platform", "python")
            self.assertEqual(code, 1, out)
            self.assertEqual(len(self.lines(out)), 1, out)
            self.assertIn(f"FAIL import-matrix {prefix}reporting/summary.py:0:import-matrix: reporting imports billing.invoice from inside billing", out)

    # ---- What git ignores is never the project's own code

    def module_lines(self, repo, platform):
        code, out = repo.run("--tree", "--only", "import-matrix", "--platform", platform)
        return code, [line.split("import-matrix: ")[1].split(" — ")[0] for line in self.lines(out)]

    def test_swift_a_package_in_a_git_ignored_build_folder_is_not_a_project_module(self):
        repo = self.repo()
        repo.write(".gitignore", "BuildOutput/\n")   # a build folder under a name of the project's own
        repo.write("Sources/Home/Home.swift", "import Utilities\npublic struct Home {}\n")
        repo.write("Sources/Utilities/Store.swift", "import Fetcher\nimport Security\npublic struct Store {}\n")
        repo.write("BuildOutput/checkouts/fetcher/Sources/Fetcher/Fetcher.swift", "public struct Fetcher {}\n")
        repo.write("BuildOutput/checkouts/fetcher/Sources/Security/Seal.swift", "public struct Seal {}\n")
        repo.commit("a shared module that imports a third-party package")
        self.assertEqual(self.module_lines(repo, "macos"), (0, []))
        repo.write(".gitignore", "")   # the same folder, once git lists it, is the project's own
        self.assertEqual(self.module_lines(repo, "macos"),
                         (1, ["Utilities (shared) imports Fetcher", "Utilities (shared) imports Security"]))

    def test_android_a_gradle_module_in_a_git_ignored_folder_is_not_a_project_module(self):
        repo = self.repo()
        repo.write(".gitignore", "generated-out/\n")
        repo.write("feature/home/src/main/kotlin/com/x/home/Home.kt", "package com.x.home\nclass Home\n")
        repo.write("core/src/main/kotlin/com/x/core/Core.kt", "package com.x.core\nimport com.vendor.Thing\nclass Core\n")
        repo.write("generated-out/vendor/src/main/kotlin/com/vendor/Thing.kt", "package com.vendor\nclass Thing\n")
        repo.commit("a shared module that imports a dependency")
        self.assertEqual(self.module_lines(repo, "android"), (0, []))

    def test_web_built_copies_in_git_ignored_folders_are_not_modules_or_packages(self):
        repo = self.repo()
        repo.write(".gitignore", "lib-out/\n")
        repo.write("package.json", {"name": "site", "workspaces": ["packages/*"]})
        repo.write("src/modules/billing/index.ts", "export const bill = 1;\n")
        repo.write("src/modules/billing/internal/secret.ts", "export const secret = 1;\n")
        repo.write("packages/ui/package.json", {"name": "@demo/ui", "main": "src/index.ts"})
        repo.write("packages/ui/src/index.ts", "export const ui = 1;\n")
        repo.write("packages/ui/lib-out/index.js", 'import { secret } from "../../../src/modules/billing/internal/secret";\n')
        repo.write("lib-out/package.json", {"name": "@demo/ui"})
        repo.commit("a workspace package with built output")
        for platform in ("web", "react-native"):
            self.assertEqual(self.module_lines(repo, platform), (0, []), platform)
        cwd = os.getcwd()
        os.chdir(repo.path)
        try:
            self.assertEqual(sorted(im.package_roots()), ["", "packages/ui"])
        finally:
            os.chdir(cwd)

    def test_python_a_git_ignored_package_beside_the_project_package_is_not_a_module(self):
        repo = self.repo()
        repo.write(".gitignore", "sandbox/\n")
        repo.write("shop/__init__.py", "")
        repo.write("shop/billing/__init__.py", "")
        repo.write("shop/billing/service.py", "def bill():\n    return 1\n")
        repo.write("shop/orders/__init__.py", "from shop.billing.service import bill\n")
        repo.write("sandbox/__init__.py", "")   # read as a second package, it stopped shop being the project package
        repo.commit("one project package")
        self.assertEqual(self.module_lines(repo, "python"), (1, ["orders imports billing.service from inside billing"]))

    def test_a_folder_that_is_not_a_git_repository_is_still_checked(self):
        with tempfile.TemporaryDirectory() as folder:
            for relative, text in (("Sources/Home/Home.swift", "public struct Home {}\n"),
                                   ("Sources/Utilities/Store.swift", "import Home\n"),
                                   (".build/checkouts/fetcher/Sources/Fetcher/Fetcher.swift", "import Home\n")):
                os.makedirs(os.path.dirname(os.path.join(folder, relative)))
                with open(os.path.join(folder, relative), "w", encoding="utf-8") as handle:
                    handle.write(text)
            cwd = os.getcwd()
            os.chdir(folder)
            try:
                failures, _, judged = im.failures_for("ios")
            finally:
                os.chdir(cwd)
        self.assertTrue(judged)
        self.assertEqual([path for path, _ in failures], ["Sources/Utilities/Store.swift"])

    # ---- No modules, the kinds file, the cycle search

    def test_a_project_with_no_modules_is_advised_never_refused(self):
        repo = self.repo()
        repo.write("package.json", {"name": "site"})
        repo.write("src/app/page.tsx", 'import { x } from "../components/x";\n')
        repo.write("src/components/x.tsx", 'import { Page } from "../app/page";\n')
        repo.commit("no modules")
        code, out = repo.run("--tree", "--platform", "web")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.lines(out), [])
        self.assertIn("ADVISORY import-matrix .:0:no-modules: no modules found", out)
        self.assertIn("[MOD-1]", out)
        repo.write("src/modules/billing/index.ts", "export const bill = 1;\n")
        repo.commit("one module")
        code, out = repo.run("--tree", "--platform", "web")
        self.assertNotIn("no-modules", out)
        self.assertIn("FAIL import-matrix src/components/x.tsx", out)   # modules exist: the whole project is judged

    def test_the_advisory_alone_runs_for_a_push_of_documents(self):
        # The pre-push hook runs this when no code changed, so the advisory shows on every push.
        repo = self.repo()
        repo.write("docs/notes.md", "notes\n")
        repo.commit("documents")
        code, out = repo.run("--tree", "--only", "no-modules", "--platform", "ios")
        self.assertEqual(code, 0, out)
        self.assertEqual([line for line in out.split("\n") if line.startswith(("ADVISORY", "FAIL"))],
                         ["ADVISORY import-matrix .:0:no-modules: " + cr.load_signature_tables()["ios"][17]["words"] + " [MOD-1]"])

    def test_a_version_one_kinds_file_is_read_as_version_two(self):
        self.assertEqual(im.migrated({"app": ["MyApp"], "feature": ["Journal"], "shared": ["Core"]}),
                         {"version": 2, "app": ["MyApp"], "module": ["Journal"], "interface": [], "shared": ["Core"]})
        repo = self.repo()
        repo.write("Sources/Journal/J.swift", "import Insights\n")
        repo.write("Sources/Insights/I.swift", "struct I {}\n")
        repo.write("Sources/Kit/K.swift", "import Journal\n")
        repo.write(".coast-eng-standards/module-kinds.json", {"app": ["App"], "feature": ["Journal", "Insights"], "shared": ["Kit"]})
        repo.commit("an old kinds file")
        failures, _, _ = self.failures(repo, "ios")
        self.assertEqual(failures, [("Sources/Kit/K.swift", "Kit (shared) imports Journal — a shared module never depends on "
                                                            "a feature module or the app [shared-never-depends-on-features]")])

    def test_the_cycle_search_names_one_shortest_cycle_per_group(self):
        edges = {"a": {"b"}, "b": {"c", "a"}, "c": {"a"}, "d": {"e"}, "e": {"d"}, "f": {"a"}}
        self.assertEqual(im.cycles(edges), [["a", "b", "a"], ["d", "e", "d"]])
        self.assertEqual(im.cycles({"a": {"b"}, "b": {"c"}}), [])


class PushPathCorrectnessTests(unittest.TestCase):
    """E2.10: the six ways the push path misjudged a change, each held by one test."""

    def setUp(self):
        self.repo = Repo()
        self.addCleanup(self.repo.cleanup)
        self.base = sh(self.repo.path, "git", "rev-parse", "HEAD")

    def test_a_binary_secret_file_is_caught_by_its_name_in_a_commit_and_in_the_index(self):
        # A .p12 adds no "+" line to any diff; the old content regex never saw it.
        full = os.path.join(self.repo.path, "Certificates/dist.p12")
        os.makedirs(os.path.dirname(full))
        with open(full, "wb") as handle:
            handle.write(b"\x30\x82\x0b\x00\x02\x01\x03\x30\x82\x0a\xff\xfe" * 20)
        head = self.repo.commit("certificate")
        code, out = self.repo.run(self.base, head, "--platform", "ios")
        self.assertEqual(code, 1)
        self.assertIn("FAIL secret-literal Certificates/dist.p12:1:secret-file:", out)
        with open(os.path.join(self.repo.path, "release.jks"), "wb") as handle:
            handle.write(b"\xfe\xed\xfe\xed\x00\x00\x00\x02" * 8)
        sh(self.repo.path, "git", "add", "release.jks")
        code, out = self.repo.run("--staged", "--platform", "ios")
        self.assertEqual(code, 1)
        self.assertIn("FAIL secret-literal release.jks:1:secret-file:", out)

    def test_a_git_mv_adds_nothing_and_a_line_added_in_the_move_is_the_only_hit(self):
        legacy = "import SwiftUI\n" + SCRIM + "".join(f"let filler{n} = {n}\n" for n in range(8))
        self.repo.write("Sources/App/Old.swift", legacy)
        base = self.repo.commit("legacy hatch")
        sh(self.repo.path, "git", "mv", "Sources/App/Old.swift", "Sources/App/Renamed.swift")
        head = self.repo.commit("moved")
        code, out = self.repo.run(base, head, "--platform", "ios")
        self.assertEqual(code, 0, out)
        self.repo.write("Sources/App/Renamed.swift", legacy + SCRIM.replace("StatusPanel", "OtherPanel"))
        sh(self.repo.path, "git", "mv", "Sources/App/Renamed.swift", "Sources/App/Moved.swift")
        head2 = self.repo.commit("moved again, one hatch added")
        code, out = self.repo.run(head, head2, "--platform", "ios")
        self.assertEqual(code, 1)
        self.assertIn("Moved.swift:11:scrim-modal", out)
        self.assertNotIn("Moved.swift:2:scrim-modal", out, "the legacy line moved with the file; it is not new")

    def test_a_builtin_reads_the_index_and_the_commit_not_the_worktree_file(self):
        view = "Sources/App/Views/HomeView.swift"
        self.repo.write(view, "import SwiftUI\nstruct HomeView: View { var body: some View { Text(Copy.title) } }\n")
        base = self.repo.commit("clean view")
        self.repo.write(view, 'import SwiftUI\nstruct HomeView: View { var body: some View { Text("Save your changes now") } }\n')
        sh(self.repo.path, "git", "add", view)
        # The worktree moves on: three imports above, and the literal gone. The index still holds it at line 2.
        self.repo.write(view, "import SwiftUI\nimport Foundation\nimport Combine\nstruct HomeView: View { var body: some View { Text(Copy.title) } }\n")
        code, out = self.repo.run("--staged", "--platform", "ios")
        self.assertEqual(code, 1, out)
        self.assertIn("HomeView.swift:2:ui-string-literal", out)
        sh(self.repo.path, "git", "commit", "-q", "-m", "literal")   # the index alone; the worktree stays dirty
        head = sh(self.repo.path, "git", "rev-parse", "HEAD")
        code, out = self.repo.run(base, head, "--platform", "ios")
        self.assertEqual(code, 1, out)
        self.assertIn("HomeView.swift:2:ui-string-literal", out)

    def test_flipping_a_plist_toggle_or_a_manifest_attribute_under_an_existing_key_is_caught(self):
        plist = "App/Info.plist"
        off = "<plist version=\"1.0\">\n<dict>\n\t<key>NSAppTransportSecurity</key>\n\t<dict>\n\t\t<key>NSAllowsArbitraryLoads</key>\n\t\t<false/>\n\t</dict>\n</dict>\n</plist>\n"
        self.repo.write(plist, off)
        base = self.repo.commit("ats off")
        self.repo.write(plist, off.replace("<false/>", "<true/>"))
        head = self.repo.commit("ats on")
        code, out = self.repo.run(base, head, "--platform", "ios")
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL rules App/Info.plist:6:plaintext-http:", out)
        android = Repo()
        self.addCleanup(android.cleanup)
        manifest = "app/src/main/AndroidManifest.xml"
        closed = ('<manifest xmlns:android="http://schemas.android.com/apk/res/android">\n<application>\n'
                  '    <receiver\n        android:name=".SyncReceiver"\n        android:exported="false">\n'
                  '        <intent-filter><action android:name="com.example.SYNC_NOW" /></intent-filter>\n'
                  '    </receiver>\n</application>\n</manifest>\n')
        android.write(manifest, closed)
        base = android.commit("closed")
        android.write(manifest, closed.replace('android:exported="false"', 'android:exported="true"'))
        head = android.commit("opened")
        code, out = android.run(base, head, "--platform", "android")
        self.assertEqual(code, 1, out)
        self.assertIn("app/src/main/AndroidManifest.xml:5:exported-component:", out)

    def test_the_tree_and_ratchet_pass_belongs_to_tree_mode_alone(self):
        # One trailing comment in the tree and no baseline: --tree refuses on the ratchet; the diff
        # scan the push runs beside it does not judge the ratchets at all — but it still holds the
        # tree-scope block signatures on the files the change touched.
        self.repo.write("Sources/App/A.swift", "let a = 1 // one\n")
        self.repo.write("Modules/Shared/Sources/Theme/Theme.swift", "enum Theme {}\n")
        self.repo.write("Modules/Home/Sources/HomeTheme.swift", "enum HomeTheme {}\n")
        head = self.repo.commit("a comment and a second theme")
        code, out = self.repo.run("--tree", "--platform", "ios")
        self.assertEqual(code, 1)
        self.assertIn("FAIL ratchet inline-comment", out)
        code, out = self.repo.run(self.base, head, "--platform", "ios")
        self.assertEqual(code, 1)
        self.assertNotIn("ratchet", out)
        self.assertIn("HomeTheme.swift:1:second-theme-file", out)
        code, out = self.repo.run(self.base, "WORKTREE", "--platform", "ios")
        self.assertNotIn("ratchet", out)

    def test_a_baseline_entry_without_a_deadline_is_refused(self):
        self.repo.write("Sources/App/A.swift", "let a = 1 // one\n")
        self.repo.write(".coast-eng-standards/ratchet-baseline.json", {"baselines": [
            {"id": "inline-comment", "count": 1, "written": "2026-09-04", "by": "adopt.py", "moves": []}]})
        self.repo.commit("undated")
        code, out = self.repo.run("--tree", "--platform", "ios")
        self.assertEqual(code, 1)
        self.assertIn("FAIL ratchet .coast-eng-standards/ratchet-baseline.json:0:inline-comment: the baseline entry for inline-comment has no deadline", out)
        self.assertEqual(self.repo.run("--has-baseline", "inline-comment")[0], 1)
        code, out = self.repo.run("--ratchet", "build-warnings", "--count", "0", "--platform", "ios")
        self.assertEqual(code, 1)
        self.assertIn("has no deadline", out)


class PlantTests(unittest.TestCase):
    """Every folded native-pattern signature: its fail plant hits, its pass plant does not."""

    def test_outside_strings_reads_code_not_quoted_sample_source(self):
        # Criterion: a test that writes a sample project's test out as text is not a weakened
        # test, inside a one-line or a multi-line literal; the same assertion as code still is.
        signature = {"id": "probe", "pattern": r"XCTAssertTrue\(\s*true\s*\)", "outside_strings": True}
        text = (
            'try "func testIt() { XCTAssertTrue(true) }".write(to: url)\n'
            'let sample = """\n'
            '    func testOK() { XCTAssertTrue(true) }\n'
            '    """\n'
            'XCTAssertTrue(true) // a real one\n'
        )
        lines = list(enumerate(text.split("\n"), 1))
        self.assertEqual([n for n, _ in cr.signature_hits(signature, lines, text)], [5])
        added = [(3, "    func testOK() { XCTAssertTrue(true) }")]
        self.assertEqual(cr.signature_hits(signature, added, text), [])

    def test_every_signature_has_both_plants_and_they_behave(self):
        tables = cr.load_signature_tables()
        checked = 0
        for platform, signatures in tables.items():
            for signature in signatures:
                if signature.get("scope") == "tree" and signature.get("kind") == "builtin":
                    continue
                folder = os.path.join(PLANTS, platform)
                names = os.listdir(folder) if os.path.isdir(folder) else []
                fail = [n for n in names if n.startswith(signature["id"] + ".fail")]
                ok = [n for n in names if n.startswith(signature["id"] + ".pass")]
                self.assertEqual(len(fail), 1, f"{platform}/{signature['id']} needs one fail plant")
                self.assertEqual(len(ok), 1, f"{platform}/{signature['id']} needs one pass plant")
                fail_path = os.path.join(folder, fail[0])
                ok_path = os.path.join(folder, ok[0])
                if signature.get("kind") == "builtin":
                    with open(fail_path, encoding="utf-8") as handle:
                        fail_hits = cr.builtin_hits(signature, fail_path.replace(".fail", ""), handle.read())
                    with open(ok_path, encoding="utf-8") as handle:
                        ok_hits = cr.builtin_hits(signature, ok_path.replace(".pass", ""), handle.read())
                else:
                    fail_hits = cr.signature_hits(signature, list(enumerate(cr.read_lines(fail_path), 1)))
                    ok_hits = cr.signature_hits(signature, list(enumerate(cr.read_lines(ok_path), 1)))
                self.assertTrue(fail_hits, f"{platform}/{signature['id']}: the fail plant did not hit")
                self.assertFalse(ok_hits, f"{platform}/{signature['id']}: the pass plant hit")
                checked += 1
        self.assertGreaterEqual(checked, 52)


class SignatureTableShapeTests(unittest.TestCase):
    """E5.2: one row per signature; the loader flattens it to the per-platform lists the
    scanner, the plants and the verifier read. The ids per platform are pinned in order so a
    row that drops a platform or moves shows here, not in a hook."""

    EXPECTED_IDS = {
        "ios": [
            "appkit-reach-through", "representable-window-reach", "window-chrome-override",
            "hidden-window-toolbar", "hand-rolled-router", "scrim-modal", "nsevent-key-monitor",
            "focus-key-override", "custom-title-bar", "custom-tab-bar", "hand-rolled-search-field",
            "custom-sidebar", "hand-drawn-progress", "custom-picker-control",
            "view-model-in-presentation", "view-model-in-let", "import-matrix", "no-modules",
            "ui-string-literal", "styling-literal", "spacing-literal", "second-theme-file",
            "env-literal", "secret-literal", "secret-file", "plaintext-http", "raw-html",
            "sql-string-assembly", "cdn-script", "blocking-call", "layer-import",
            "viewmodel-ui-import", "destructive-default-key", "manual-plural", "ui-string-concat",
            "format-on-catalog-string",
            "baked-case", "one-catalog-per-locale", "english-key", "fixed-text-size",
            "fixed-screen-size", "test-criterion-tag", "hermetic-test", "test-weakened",
            "pii-in-log", "inline-comment", "retired-wording", "type-size", "money-float",
            "doc-comments", "unreached-view", "unfinished-function"],
        "macos": [
            "appkit-reach-through", "representable-window-reach", "window-chrome-override",
            "hidden-window-toolbar", "hand-rolled-router", "scrim-modal", "nsevent-key-monitor",
            "focus-key-override", "custom-title-bar", "custom-tab-bar", "hand-rolled-search-field",
            "custom-sidebar", "hand-drawn-progress", "custom-picker-control",
            "view-model-in-presentation", "view-model-in-let", "import-matrix", "no-modules",
            "ui-string-literal", "styling-literal", "spacing-literal", "second-theme-file",
            "env-literal", "secret-literal", "secret-file", "plaintext-http", "raw-html",
            "sql-string-assembly", "cdn-script", "blocking-call", "layer-import",
            "viewmodel-ui-import", "destructive-default-key", "manual-plural", "ui-string-concat",
            "format-on-catalog-string",
            "baked-case", "one-catalog-per-locale", "english-key", "fixed-text-size",
            "fixed-screen-size", "test-criterion-tag", "hermetic-test", "test-weakened",
            "pii-in-log", "inline-comment", "retired-wording", "type-size", "money-float",
            "doc-comments", "unreached-view", "unfinished-function"],
        "android": [
            "androidview-bridge", "window-flags-override", "on-back-pressed-override",
            "scrim-modal", "hand-rolled-navigator", "custom-tab-bar", "hand-drawn-progress",
            "reflection-reach", "custom-picker-control", "import-matrix", "no-modules", "ui-string-literal",
            "styling-literal", "spacing-literal", "second-theme-file", "env-literal",
            "secret-literal", "secret-file", "plaintext-http", "raw-html", "exported-component",
            "sql-string-assembly", "cdn-script", "blocking-call", "layer-import",
            "viewmodel-ui-import", "destructive-default-key", "manual-plural", "ui-string-concat",
            "baked-case", "one-catalog-per-locale", "english-key", "fixed-text-size",
            "fixed-screen-size", "test-criterion-tag", "hermetic-test", "test-weakened",
            "pii-in-log", "inline-comment", "retired-wording", "type-size", "money-float",
            "doc-comments", "unreached-view", "unfinished-function"],
        "web": [
            "dom-reach-through", "inner-html-write", "div-as-button", "scrim-modal",
            "history-reach", "positive-tabindex", "custom-select", "hand-drawn-progress",
            "import-matrix", "no-modules", "ui-string-literal", "styling-literal", "spacing-literal",
            "second-theme-file", "env-literal", "secret-literal", "secret-file", "plaintext-http",
            "raw-html", "sql-string-assembly", "cdn-script", "blocking-call", "layer-import",
            "destructive-default-key", "manual-plural", "ui-string-concat", "baked-case",
            "one-catalog-per-locale", "english-key", "fixed-text-size", "fixed-screen-size",
            "test-criterion-tag", "hermetic-test", "test-weakened", "pii-in-log", "inline-comment",
            "retired-wording", "type-size", "money-float", "doc-comments", "unreached-view", "unfinished-function"],
        "react-native": [
            "scrim-modal", "native-module-reach", "uimanager-reach", "hand-rolled-navigator",
            "custom-tab-bar", "hand-drawn-progress", "dangerous-navigation-state", "import-matrix", "no-modules",
            "ui-string-literal", "styling-literal", "spacing-literal", "second-theme-file",
            "env-literal", "secret-literal", "secret-file", "plaintext-http", "raw-html",
            "sql-string-assembly", "cdn-script", "blocking-call", "layer-import",
            "destructive-default-key", "manual-plural", "ui-string-concat", "baked-case",
            "one-catalog-per-locale", "english-key", "fixed-text-size", "fixed-screen-size",
            "test-criterion-tag", "hermetic-test", "test-weakened", "pii-in-log", "inline-comment",
            "retired-wording", "type-size", "money-float", "doc-comments", "unreached-view", "unfinished-function"],
        "python": [
            "import-matrix", "no-modules", "ui-string-literal", "env-literal", "secret-literal", "secret-file",
            "plaintext-http", "raw-html", "dangerous-eval", "shell-injection",
            "sql-string-assembly", "cdn-script", "blocking-call", "layer-import",
            "hand-rolled-password-hash", "hand-rolled-query-parse", "hand-rolled-arg-parse",
            "fixed-screen-size", "test-criterion-tag", "hermetic-test", "test-weakened",
            "pii-in-log", "inline-comment", "retired-wording", "type-size", "money-float",
            "doc-comments", "unreached-view", "unfinished-function"],
    }

    def test_every_platform_list_has_the_same_ids_in_the_same_order(self):
        tables = cr.load_signature_tables()
        self.assertEqual({platform: [s["id"] for s in sigs] for platform, sigs in tables.items()}, self.EXPECTED_IDS)

    def test_every_flattened_entry_carries_the_fields_the_scanner_reads(self):
        for platform, signatures in cr.load_signature_tables().items():
            for signature in signatures:
                where = f"{platform}/{signature.get('id')}"
                for key in ("id", "rule", "severity", "scope", "words"):
                    self.assertIsInstance(signature.get(key), str, f"{where}: {key}")
                self.assertIn(signature["severity"], ("block", "ratchet", "advisory"), where)
                self.assertIn(signature["scope"], ("added", "tree"), where)
                if signature.get("kind") == "builtin":
                    self.assertIsInstance(signature.get("applies_to", []), list, where)  # a tree built-in walks on its own
                else:
                    self.assertIsInstance(signature.get("applies_to"), list, where)
                    self.assertIsInstance(signature.get("pattern"), str, f"{where}: a regex signature needs a pattern")
                self.assertNotIn("platforms", signature, f"{where}: the platform entry is flattened, not carried")

    def test_the_platform_entry_lays_over_the_row(self):
        tables = cr.flatten_signatures({"signatures": [
            {"id": "x", "rule": "R-1", "severity": "block", "scope": "added", "applies_to": ["*"], "words": "shared",
             "platforms": {"ios": {"files": ["**/*.swift"], "pattern": "a"}, "web": {"pattern": "b", "words": "web's own"}}},
            {"id": "y", "rule": "R-2", "severity": "advisory", "scope": "tree", "applies_to": ["ui"], "words": "only web",
             "platforms": {"web": {"pattern": "c"}}}]})
        self.assertEqual(list(tables), ["ios", "web"])
        self.assertEqual(tables["ios"], [{"id": "x", "rule": "R-1", "severity": "block", "scope": "added", "applies_to": ["*"],
                                         "words": "shared", "files": ["**/*.swift"], "pattern": "a"}])
        self.assertEqual([s["id"] for s in tables["web"]], ["x", "y"])
        self.assertEqual((tables["web"][0]["words"], tables["web"][0]["pattern"]), ("web's own", "b"))
        self.assertNotIn("files", tables["web"][0])
        self.assertEqual(cr.flatten_signatures({}), {})

    def test_no_platform_entry_repeats_the_rows_value(self):
        """A platform value equal to the row's is a copy; the row already says it."""
        with open(cr.SIGNATURES_FILE, encoding="utf-8") as handle:
            document = json.load(handle)
        for row in document["signatures"]:
            self.assertTrue(row.get("platforms"), f"{row['id']}: a row with no platform runs nowhere")
            for platform, own in row["platforms"].items():
                for key, value in own.items():
                    if key in row:
                        self.assertNotEqual(value, row[key], f"{row['id']}/{platform}: {key} repeats the row")


class WebPrecisionTests(unittest.TestCase):
    """E2.11: ordinary TypeScript is not copy, the bound strings home is the one catalog, and
    prettier's one-name-per-line imports reach the import matrix."""

    def setUp(self):
        self.repo = Repo()
        self.addCleanup(self.repo.cleanup)
        self.base = sh(self.repo.path, "git", "rev-parse", "HEAD")

    def plant(self, name):
        with open(os.path.join(PLANTS, "web", name), encoding="utf-8") as handle:
            return handle.read()

    def hits_of(self, out, signature_id):
        return [line for line in out.splitlines() if line.startswith("FAIL") and f":{signature_id}:" in line]

    def test_named_imports_comparisons_and_generics_are_not_copy(self):
        self.repo.write("src/pages/Home.tsx", self.plant("ui-string-literal.pass.tsx"))
        head = self.repo.commit("ordinary code")
        _, out = self.repo.run(self.base, head, "--platform", "web")
        self.assertEqual(self.hits_of(out, "ui-string-literal"), [])
        self.repo.write("src/pages/Home.tsx", self.plant("ui-string-literal.fail.tsx"))
        head = self.repo.commit("copy")
        code, out = self.repo.run(self.base, head, "--platform", "web")
        self.assertEqual(code, 1)
        lines = [line.split(":")[1] for line in self.hits_of(out, "ui-string-literal")]
        self.assertEqual(lines, ["3", "5", "8"], out)  # between tags, and bare text on its own line — twice

    def test_the_bound_strings_home_is_the_one_catalog_and_rebinding_moves_it(self):
        for path in ("locales/en.json", "locales/fr.json", "locales/en/common.json", "src/i18n/en.json"):
            self.repo.write(path, {"home": {"save": "Save"}})
        self.repo.commit("catalogs in the strings home")
        _, out = self.repo.run("--tree", "--platform", "web")
        self.assertEqual(self.hits_of(out, "one-catalog-per-locale"), [], out)
        self.repo.write("src/features/billing/locales/en.json", {"billing": {"pay": "Pay now"}})
        self.repo.write("src/features/billing/locales/fr/billing.json", {"billing": {"pay": "Payer"}})
        self.repo.commit("a module owns its catalog")
        _, out = self.repo.run("--tree", "--platform", "web")
        self.assertEqual(self.hits_of(out, "one-catalog-per-locale"), [], out)
        self.repo.write("src/features/billing/messages.json", {"billing": {"pay": "Pay now"}})
        self.repo.commit("a second catalog beside a feature")
        _, out = self.repo.run("--tree", "--platform", "web")
        self.assertEqual([line.split(" ")[2].split(":")[0] for line in self.hits_of(out, "one-catalog-per-locale")],
                         ["src/features/billing/messages.json"])
        self.repo.write(".coast-eng-standards/paths.json", {"classes": {"strings": ["src/features/**/messages.json"]}})
        self.repo.commit("the project binds its strings home elsewhere")
        _, out = self.repo.run("--tree", "--platform", "web")
        flagged = sorted(line.split(" ")[2].split(":")[0] for line in self.hits_of(out, "one-catalog-per-locale"))
        self.assertNotIn("src/features/billing/messages.json", flagged)
        self.repo.write("translations.json", {"home": {"save": "Save"}})
        self.repo.commit("a loose table outside the strings home")
        _, out = self.repo.run("--tree", "--platform", "web")
        self.assertIn("translations.json", [line.split(" ")[2].split(":")[0] for line in self.hits_of(out, "one-catalog-per-locale")])

    def test_a_named_list_broken_over_lines_reaches_the_import_matrix(self):
        multi_line = 'import type {\n  Thing,\n  Other as Renamed,\n} from "../../Profile/src/thing";\nexport const home = 1;\n'
        self.assertEqual(im.typescript_imports(multi_line), ["../../Profile/src/thing"])
        self.repo.write("package.json", {"name": "shop"})
        self.repo.write("Modules/Home/src/index.ts", multi_line)
        self.repo.write("Modules/Profile/src/index.ts", "export const Thing = 1;\n")
        self.repo.write("Modules/Profile/src/thing.ts", "export const Thing = 1;\nexport const Other = 2;\n")
        self.repo.commit("cross import over several lines")
        code, out = self.repo.run("--tree", "--platform", "web")
        self.assertEqual(code, 1)
        self.assertIn("FAIL import-matrix Modules/Home/src/index.ts:0:import-matrix: Modules/Home imports Modules/Profile/src/thing.ts "
                      "from inside Modules/Profile — come in through its front door (Modules/Profile/src/index.ts)", out)


if __name__ == "__main__":
    unittest.main()


class ToolLogAndPerFileRatchetTests(unittest.TestCase):
    """The one reader of a tool's warning lines, and a scoped run judged against the baseline's per-file map (E8)."""

    def setUp(self):
        self.repo = Repo()
        self.addCleanup(self.repo.cleanup)

    def log(self, name, text):
        self.repo.write(name, text)
        return os.path.join(self.repo.path, name)

    def baseline(self, signature_id, count, files=None):
        entry = {"id": signature_id, "count": count, "deadline": "2026-12-03", "written": "2026-09-04", "by": "adopt.py", "moves": []}
        if files is not None:
            entry["files"] = files
        self.repo.write(".coast-eng-standards/ratchet-baseline.json", {"baselines": [entry]})

    def test_warnings_are_distinct_lines_and_findings_are_every_line(self):
        log = self.log("build.log", "Sources/App/A.swift:1:1: warning: w\nSources/App/A.swift:1:1: warning: w\n"
                                    "Sources/App/B.swift:2:2: warning: x\nSources/App/B.swift:3:3: error: e\nnot a finding\n")
        cwd = os.getcwd()
        os.chdir(self.repo.path)
        try:
            self.assertEqual(cr.tool_log_counts(log, "warnings"), {"Sources/App/A.swift": 1, "Sources/App/B.swift": 1})
            self.assertEqual(cr.tool_log_counts(log, "findings"), {"Sources/App/A.swift": 2, "Sources/App/B.swift": 2})
            absolute = self.log("abs.log", os.path.join(self.repo.path, "Sources/App/A.swift") + ":1:1: warning: w\n")
            self.assertEqual(cr.tool_log_counts(absolute, "warnings"), {"Sources/App/A.swift": 1}, "paths come back repository-relative")
        finally:
            os.chdir(cwd)

    def test_measure_prints_the_total_and_one_line_per_file(self):
        log = self.log("lint.log", "Sources/App/A.swift:1:1: warning: w\nSources/App/B.swift:2:2: error: e\nSources/App/B.swift:3:3: error: e\n")
        code, out = self.repo.run("--measure", "lint-findings", "--log", log)
        self.assertEqual(code, 0, out)
        self.assertEqual(out.splitlines(), ["MEASURE lint-findings 3", "MEASURE-FILE lint-findings 1 Sources/App/A.swift",
                                            "MEASURE-FILE lint-findings 2 Sources/App/B.swift"])

    def test_a_log_is_judged_like_a_count_when_the_run_was_whole(self):
        self.baseline("build-warnings", 2)
        log = self.log("build.log", "Sources/App/A.swift:1:1: warning: w\nSources/App/B.swift:2:2: warning: x\n")
        code, out = self.repo.run("--ratchet", "build-warnings", "--log", log, "--platform", "ios", "--today", "2026-09-04")
        self.assertEqual(code, 0, out)
        self.assertIn("OK ratchet build-warnings: 2 reported, equal to the baseline", out)

    def test_a_scoped_run_is_judged_over_its_files_against_the_map(self):
        self.baseline("build-warnings", 5, {"Sources/App/A.swift": 2, "Sources/Other/C.swift": 3})
        listing = self.log("measured.txt", "Sources/App/A.swift\nSources/App/B.swift\n")
        # A's two warnings again, B clean: equal over the two measured files; C's three are untouched.
        log = self.log("build.log", "Sources/App/A.swift:1:1: warning: w\nSources/App/A.swift:2:1: warning: w2\n")
        code, out = self.repo.run("--ratchet", "build-warnings", "--log", log, "--measured", listing, "--platform", "ios", "--today", "2026-09-04")
        self.assertEqual(code, 0, out)
        self.assertIn("2 reported over the 2 file(s) this push measured, equal to the baseline", out)
        # One new warning in B (a file the map does not carry) refuses, and names the file.
        log = self.log("build.log", "Sources/App/A.swift:1:1: warning: w\nSources/App/A.swift:2:1: warning: w2\nSources/App/B.swift:1:1: warning: new\n")
        code, out = self.repo.run("--ratchet", "build-warnings", "--log", log, "--measured", listing, "--platform", "ios", "--today", "2026-09-04")
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL ratchet build-warnings: 3 reported over the 2 file(s) this push measured, above the baseline of 2", out)
        self.assertIn("FAIL ratchet Sources/App/B.swift:0:build-warnings: 1 reported, 0 in the baseline [C-4]", out)
        # A file the listing forgot but the tool reported on is judged too — a warning cannot hide there.
        log = self.log("build.log", "Sources/Other/C.swift:1:1: warning: w\n")
        code, out = self.repo.run("--ratchet", "build-warnings", "--log", log, "--measured", listing, "--platform", "ios", "--today", "2026-09-04")
        self.assertEqual(code, 0, out)
        self.assertIn("1 reported over the 3 file(s) this push measured, below the baseline of 5", out)

    def test_without_the_map_a_scoped_run_cannot_be_judged(self):
        self.baseline("build-warnings", 2)
        listing = self.log("measured.txt", "Sources/App/A.swift\n")
        log = self.log("build.log", "")
        code, out = self.repo.run("--ratchet", "build-warnings", "--log", log, "--measured", listing, "--platform", "ios")
        self.assertEqual(code, 2)
        self.assertIn("has no per-file map", out)
        self.assertEqual(self.repo.run("--has-baseline", "build-warnings")[0], 0)
        self.assertEqual(self.repo.run("--has-baseline", "build-warnings", "--per-file")[0], 1)
        self.baseline("build-warnings", 2, {"Sources/App/A.swift": 2})
        self.assertEqual(self.repo.run("--has-baseline", "build-warnings", "--per-file")[0], 0)
