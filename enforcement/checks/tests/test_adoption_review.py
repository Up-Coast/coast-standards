"""Tests for the installer preview's measurement of an existing project (adoption_review.py).

Installing the checks and bringing existing code into compliance are two pieces of work, and the
preview shows the second without doing the first. Each test builds a throwaway project the way a
real one arrives: an app that was never split into modules, an app that already follows the module
rules, a project on the older ``.coast`` layout and one on the current layout. The promises:

- the preview measures and writes nothing, inside or outside ``.git``;
- the modules it lists are the ones the module check recognises, never a count of folders;
- what it could not measure, or cannot judge, is printed as such, never as a pass;
- neither the preview nor a finished install says the project complies.

Run from the repo root:  python3 tools/run_tests.py test_adoption_review
"""

import hashlib
import json
import os
import subprocess
import sys
import unittest

CHECKS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_hooks_and_adopt import PLANTED_VIEW, Project  # noqa: E402
from xcode_fixture import SCHEME_PATH, app_project, scheme_text  # noqa: E402

VERDICT_WORDS = ("compliant", "complies", "in compliance", "passes the standards", "meets the standards")
OVERVIEW = "# {name}\n\n{name} holds one job of the product and is entered through its public interface.\n"


def git_state(project):
    """Every file under .git that is not git's own bookkeeping of a read, with its checksum."""
    found = {}
    for root, dirs, names in os.walk(os.path.join(project.path, ".git")):
        dirs[:] = [name for name in dirs if name != "objects"]
        for name in names:
            full = os.path.join(root, name)
            if name == "index":
                continue   # `git status` refreshes the stat cache inside it; the staged content is checked through the snapshot
            with open(full, "rb") as handle:
                found[os.path.relpath(full, project.path)] = hashlib.sha256(handle.read()).hexdigest()
    return found


def rows(out):
    """The measurement's rows by label, from the installer's output."""
    block = out[out.index("Where this project stands"):]
    found = {}
    for line in block.splitlines()[1:]:
        if line.startswith("  "):
            found[line[2:24].strip()] = line[24:].strip()
    return block, found


class PreviewCase(unittest.TestCase):
    def setUp(self):
        self.project = Project()
        self.addCleanup(self.project.cleanup)

    def preview(self, *extra):
        """The installer preview, with the proof that it changed nothing."""
        before, state = self.project.snapshot(), git_state(self.project)
        code, out = self.project.adopt("--dry-run", *extra)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.project.snapshot(), before, "the preview wrote into the project")
        self.assertEqual(git_state(self.project), state, "the preview wrote into .git")
        self.assertIn("nothing was written, installed or built", out)
        return out

    def assert_no_verdict(self, out):
        for word in VERDICT_WORDS:
            self.assertNotIn(word, out.lower())


class LegacySingleModuleTests(PreviewCase):
    """An app that was never split: one target, many folders, text written in its views."""

    def setUp(self):
        super().setUp()
        self.project.write("Sources/App/Views/HomeView.swift", PLANTED_VIEW)
        for folder in ("Features/Journal", "Features/Settings", "Services", "Models", "Helpers"):
            self.project.write(f"Sources/App/{folder}/Thing.swift", "import Foundation\nstruct Thing { let name: String }\n")
        self.project.commit("the app as it arrived")

    def test_the_preview_measures_the_project_and_leaves_every_file_alone(self):
        out = self.preview()
        block, found = rows(out)
        self.assertIn("none yet", found["installation"])
        self.assertTrue(found["rules, whole tree"].startswith("0 refusal(s)"), block)
        # The view's literal is existing code: nothing refuses it until its line is edited, and the preview says both.
        self.assertIn("1 line(s) in", found["rules, existing code"])
        self.assertIn("ui-string-literal 1", found["rules, existing code"])
        self.assertIn("waits until its line is next edited", found["rules, existing code"])
        self.assertNotIn("The exception is", found["rules, existing code"])
        self.assertIn("missing module overview", found["documentation"])
        self.assertIn("0 test file(s)", found["tests"])
        self.assertIn("nothing proves any behaviour yet", found["tests"])
        self.assertIn("no owners file", found["ownership"])

    def test_a_rule_judged_on_the_whole_changed_file_is_not_said_to_wait_for_its_line(self):
        """A screen that reads storage is refused at the next commit that changes its file at all,
        whichever line the commit edits. The preview once said every existing line waits for its own edit."""
        screen = "import SwiftUI\nimport SwiftData\n\nstruct ShelfView: View {\n    @Query var rows: [Row]\n    var body: some View { EmptyView() }\n}\n"
        self.project.write("Sources/App/Views/ShelfView.swift", screen)
        self.project.commit("a screen that reads storage")
        block, found = rows(self.preview())
        self.assertIn("layer-import 2", found["rules, whole tree"], block)
        self.assertIn("The exception is layer-import: a commit that changes a file is refused on every such line in that file",
                      found["rules, existing code"], block)
        # The preview's claim, checked against the scanner: one added blank line, and the commit's scan refuses the file.
        self.project.write("Sources/App/Views/ShelfView.swift", screen + "\n")
        done = subprocess.run([sys.executable, os.path.join(CHECKS_DIR, "check_rules.py"), "--files",
                               "Sources/App/Views/ShelfView.swift", "--platform", "ios"],
                              cwd=self.project.path, capture_output=True, text=True)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("ShelfView.swift:2:layer-import", done.stdout)

    def test_a_count_of_folders_is_never_a_count_of_modules(self):
        block, found = rows(self.preview())
        # Seven folders hold code; the module check recognises one module, and the preview asks for no number.
        self.assertTrue(found["modules"].startswith("1 recognised under the swift layout: App (app)"), block)
        self.assertIn("not a number to reach", found["modules"])
        self.assertIn("a count of folders is not a count of modules", found["modules"])
        for folder in ("Journal", "Settings", "Services", "Models", "Helpers"):
            self.assertNotIn(folder, found["modules"])

    def test_module_rules_that_cannot_be_judged_are_not_reported_as_passing(self):
        block, found = rows(self.preview())
        self.assertTrue(found["module rules"].startswith("NOT JUDGED"), block)
        self.assertNotIn("0 failure(s)", found["module rules"])
        self.assertIn("build and its warnings, lint, format, the tests' results and duplicated code", found["not measured here"])
        self.assertIn("module boundaries", found["for a reviewer"])
        self.assertIn("data boundaries", found["for a reviewer"])
        self.assertIn("who owns what", found["for a reviewer"])

    def test_neither_the_preview_nor_the_install_declares_compliance(self):
        out = self.preview()
        self.assert_no_verdict(out)
        self.assertIn("This is a measurement, not a verdict. Installing the checks does not make existing code comply.", out)
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        self.assert_no_verdict(out)
        self.assertIn("The checks are installed. That is not compliance", out)
        self.assertIn("Installation alone does not verify pending changes.", out)

    def test_a_measurement_that_could_not_run_is_said_not_passed(self):
        # A module declaration file that is not a table stops the module walk. The preview still ends, and says so.
        self.project.write(".coast-eng-standards/module-kinds.json", "[]\n")
        self.project.commit("a broken declaration")
        block, found = rows(self.preview())
        # The whole-tree scan runs the module check, so it stops too. A scan that stopped found nothing and proves nothing.
        for label in ("rules, whole tree", "rules, existing code", "modules", "documentation"):
            self.assertTrue(found[label].startswith("NOT MEASURED"), block)
        self.assertNotIn("module rules", found)
        self.assertNotIn("0 refusal(s)", block)
        self.assertNotIn("0 gap(s)", block)


class CompliantAppTests(PreviewCase):
    """An app already split into modules with an interface, overviews, documented functions and a test."""

    def setUp(self):
        super().setUp()
        project = self.project
        os.remove(os.path.join(project.path, "Sources/App/One.swift"))
        project.write("Sources/App/README.md", OVERVIEW.format(name="App"))
        project.write("Sources/App/Wiring.swift",
                      "import Journal\nimport JournalInterface\n\n/// Builds the journal the app shows.\n"
                      "func makeJournal() -> JournalReading { Journal() }\n")
        project.write("Sources/JournalInterface/README.md", OVERVIEW.format(name="JournalInterface"))
        project.write("Sources/JournalInterface/JournalReading.swift",
                      "/// What the app may ask the journal.\npublic protocol JournalReading {\n"
                      "    /// The number of entries written so far.\n    func count() -> Int\n}\n")
        project.write("Sources/Journal/README.md", OVERVIEW.format(name="Journal"))
        project.write("Sources/Journal/Journal.swift",
                      "import JournalInterface\n\n/// The journal kept on this device.\npublic struct Journal: JournalReading {\n"
                      "    /// Creates an empty journal.\n    public init() {}\n\n"
                      "    /// The number of entries written so far.\n    public func count() -> Int { 0 }\n}\n")
        project.write("Tests/JournalTests/JournalTests.swift",
                      "import Testing\n@testable import Journal\n\n/// AC-1: a new journal holds no entries.\n"
                      "@Test func aNewJournalIsEmpty() { #expect(Journal().count() == 0) }\n")
        project.write("CODEOWNERS", "Sources/Journal/ @journal-owner\n")
        project.commit("a modular app")

    def test_a_compliant_app_measures_clean_and_is_still_not_declared_compliant(self):
        out = self.preview()
        block, found = rows(out)
        self.assertTrue(found["rules, whole tree"].startswith("0 refusal(s)"), block)
        self.assertTrue(found["rules, existing code"].startswith("0 line(s)"), block)
        self.assertTrue(found["modules"].startswith("3 recognised under the swift layout: App (app), Journal (module), "
                                                    "JournalInterface (interface)"), block)
        self.assertTrue(found["module rules"].startswith("0 failure(s); 1 interface module(s)"), block)
        self.assertIn("reviewer's call", found["module rules"])
        self.assertTrue(found["documentation"].startswith("0 gap(s)"), block)
        self.assertIn("1 test file(s)", found["tests"])
        self.assertIn("Whether they pass, and what they cover, is not measured here", found["tests"])
        self.assertIn("CODEOWNERS exists", found["ownership"])
        self.assertIn("not something a check reads", found["ownership"])
        # Clean numbers are still numbers: the reviewer's part and the unmeasured part stay on the page.
        self.assertIn("for a reviewer", found)
        self.assertIn("not measured here", found)
        self.assertIn("This is a measurement, not a verdict.", out)
        self.assert_no_verdict(out)

    def test_a_module_that_reaches_into_another_implementation_is_counted(self):
        self.project.write("Sources/Settings/README.md", OVERVIEW.format(name="Settings"))
        self.project.write("Sources/Settings/Settings.swift", "import Journal\n\n/// The settings screen's state.\nstruct Settings {}\n")
        self.project.commit("a feature that skips the interface")
        block, found = rows(self.preview())
        self.assertTrue(found["module rules"].startswith("1 failure(s)"), block)
        # The whole-tree scan refuses the same import. The row counts it by rule and says what it will block.
        self.assertTrue(found["rules, whole tree"].startswith("1 refusal(s) in 1 file(s): import-matrix 1."), block)
        self.assertIn("a push to the default branch is refused until these are fixed or a person excuses them", found["rules, whole tree"])


class LayoutTests(PreviewCase):
    def test_an_installation_on_the_older_layout_is_read_where_it_is(self):
        project = self.project
        project.write("Sources/Core/Core.swift", "/// The shared arithmetic.\npublic func double(_ value: Int) -> Int { value * 2 }\n")
        project.write(".coast/standards-version", "2.9.0\n")
        project.write(".coast/platform", "ios\n")
        project.write(".coast/config.json", json.dumps({"owner": {"name": "Kim"}}))
        project.write(".coast/installed.json", '{"files":[]}')
        # The old folder declares Core a feature module; by its name alone it would read as a shared one.
        project.write(".coast/module-kinds.json", json.dumps({"version": 2, "module": ["Core"]}))
        project.commit("an old installation")
        before, state = project.snapshot(), git_state(project)
        code, out = project.adopt("--dry-run")
        self.assertEqual(code, 0, out)
        self.assertEqual(project.snapshot(), before)
        self.assertEqual(git_state(project), state)
        self.assertIn("Migration preview only. No files changed.", out)
        block, found = rows(out)
        self.assertIn("version 2.9.0 in .coast, the older layout", found["installation"])
        self.assertIn("the install moves it to .coast-eng-standards first", found["installation"])
        self.assertIn("Core (module)", found["modules"], block)
        self.assertNotIn("NOT JUDGED", found["module rules"])
        self.assertFalse(os.path.exists(os.path.join(project.path, ".coast-eng-standards")))

    def test_an_installation_on_the_current_layout_is_measured_again_without_a_change(self):
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        self.project.commit("the standards")
        version = self.project.read(".coast-eng-standards/standards-version").strip()
        block, found = rows(self.preview())
        self.assertEqual(found["installation"], f"version {version} in .coast-eng-standards, the current layout", block)
        # The installed checks are the layer's own files: the measurement counts the project's code, not them.
        self.assertIn("in 3 code file(s)", found["rules, existing code"])

    def test_an_xcode_project_shows_what_its_files_prove_about_its_tests(self):
        project = self.project
        os.remove(os.path.join(project.path, "Package.swift"))
        project.write("App.xcodeproj/project.pbxproj", app_project().text())
        project.write(SCHEME_PATH, scheme_text(("CoreTests", "AppTests")))
        project.commit("an Xcode app")
        block, found = rows(self.preview())
        self.assertIn("test targets: AppTests, AppUITests, CoreTests, OtherTests", block)

    def test_the_ci_template_line_promises_no_schedule(self):
        code, out = self.project.adopt("--dry-run", "--ci")
        self.assertEqual(code, 0, out)
        self.assertIn("ci: nothing was scheduled.", out)
        self.assertIn("`nightly.py verify` before a deploy", out)
        self.assertNotIn("the nightly deploy is a scheduled job", out)


if __name__ == "__main__":
    unittest.main()
