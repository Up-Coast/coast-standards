"""What an Xcode project proves about a change's tests (xcode_graph.py), on project files written here.

The fixtures are real ``project.pbxproj``, ``.xcscheme`` and ``.xctestplan`` text; nothing
here needs Xcode. The hook's use of the selection, with a recording ``xcodebuild``, is in
``XcodeHookTests``.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True

import xcode_graph  # noqa: E402
from test_hooks_and_adopt import clean_env, sh  # noqa: E402
from xcode_fixture import (APP, FRAMEWORK, SCHEME_PATH, UNIT, Fixture, Pbx, XcodeProjectCase, app_project,  # noqa: E402
                           scheme_text)

class SelectionTests(Fixture):
    def test_a_leaf_change_selects_the_test_targets_that_depend_on_it_and_no_other(self):
        self.app()
        chosen = self.select("App/Home.swift")
        self.assertEqual(chosen.kind, "selected", chosen.reason)
        self.assertEqual(chosen.identifiers, ["-only-testing:AppTests", "-only-testing:AppUITests"])
        self.assertIn("App", chosen.reason)

    def test_a_shared_change_selects_every_consumer_s_tests(self):
        # Core is linked by App, so a change in Core reaches Core's own tests and both of App's.
        self.app()
        chosen = self.select("Core/Money.swift")
        self.assertEqual(chosen.identifiers, ["-only-testing:AppTests", "-only-testing:AppUITests", "-only-testing:CoreTests"])

    def test_a_target_that_imports_a_changed_module_is_a_consumer_without_a_declared_dependency(self):
        # Kit is found by Xcode's implicit dependencies: no target lists it, and Shop's sources import it.
        # A change to Kit's public code must still reach Shop's tests.
        pbx = Pbx()
        pbx.target("Kit", FRAMEWORK, files=["Kit/Price.swift"], settings='PRODUCT_NAME = "Kit";')
        pbx.target("Shop", APP, files=["Shop/Cart.swift"])
        pbx.target("ShopTests", UNIT, files=["ShopTests/CartChecks.swift"], host="Shop")
        pbx.target("Alone", FRAMEWORK, files=["Alone/Thing.swift"])
        pbx.target("AloneTests", UNIT, files=["AloneTests/ThingChecks.swift"], deps=["Alone"])
        self.write("App.xcodeproj/project.pbxproj", pbx.text())
        self.write(SCHEME_PATH, scheme_text(["ShopTests", "AloneTests"]))
        self.write("Kit/Price.swift", "public struct Price {}\n")
        self.write("Shop/Cart.swift", "import Foundation\n@preconcurrency import Kit\nstruct Cart { var price: Price }\n")
        self.write("Alone/Thing.swift", "// import Kit is only mentioned here\nimport Foundation\n")
        chosen = self.select("Kit/Price.swift")
        self.assertEqual(chosen.identifiers, ["-only-testing:ShopTests"])

    def test_a_file_name_alone_selects_nothing(self):
        # OtherTests/WidgetTests.swift is named after App/Widget.swift and depends on nothing in App:
        # the name is not proof, so it is not selected.
        self.app()
        chosen = self.select("App/Widget.swift")
        self.assertNotIn("-only-testing:OtherTests", chosen.identifiers)
        self.assertNotIn("WidgetTests", " ".join(chosen.identifiers))

    def test_changed_test_files_select_the_classes_they_declare_not_the_file_s_name(self):
        self.app()
        chosen = self.select("AppTests/HomeChecks.swift")
        self.assertEqual(chosen.identifiers, ["-only-testing:AppTests/HomeScreenTests"])
        # A test helper declares no test class, so its whole target runs.
        chosen = self.select("AppTests/Support.swift")
        self.assertEqual(chosen.identifiers, ["-only-testing:AppTests"])
        # A source file beside a test file: the targets that depend on the source, whole.
        chosen = self.select("AppTests/HomeChecks.swift", "Core/Dates.swift")
        self.assertEqual(chosen.identifiers, ["-only-testing:AppTests", "-only-testing:AppUITests", "-only-testing:CoreTests"])

    def test_a_deleted_file_still_listed_by_its_target_selects_that_target_s_tests(self):
        self.app()
        os.remove(os.path.join(self.root, "App/Widget.swift"))
        self.assertEqual(self.select("App/Widget.swift").identifiers, ["-only-testing:AppTests", "-only-testing:AppUITests"])

    def test_a_file_in_no_target_runs_the_whole_scheme_with_the_reason(self):
        self.app()
        self.write("App/New.swift", "import Foundation\n")
        chosen = self.select("App/New.swift")
        self.assertEqual((chosen.kind, chosen.identifiers), ("whole", []))
        self.assertIn("App/New.swift is listed in no target", chosen.reason)

    def test_project_configuration_runs_the_whole_scheme(self):
        self.app()
        for path in ("App.xcodeproj/project.pbxproj", "Config/Debug.xcconfig", "App.xctestplan", SCHEME_PATH,
                     "project.yml", "App/Info.plist", "Packages/Kit/Package.swift"):
            chosen = self.select("App/Home.swift", path)
            self.assertEqual(chosen.kind, "whole", path)
            self.assertIn(path, chosen.reason)

    def test_a_change_inside_a_local_swift_package_runs_the_whole_scheme(self):
        pbx = app_project()
        pbx.local_package("Packages/Kit")
        self.app()
        self.write("App.xcodeproj/project.pbxproj", pbx.text())
        self.write("Packages/Kit/Sources/Kit/Kit.swift", "public struct Kit {}\n")
        chosen = self.select("Packages/Kit/Sources/Kit/Kit.swift")
        self.assertEqual(chosen.kind, "whole")
        self.assertIn("local Swift package Packages/Kit", chosen.reason)

    def test_no_project_no_scheme_file_and_an_unreadable_project_run_the_whole_scheme(self):
        chosen = self.select("App/Home.swift")
        self.assertEqual(chosen.kind, "whole")
        self.assertIn("no .xcodeproj", chosen.reason)
        self.app()
        os.remove(os.path.join(self.root, SCHEME_PATH))
        chosen = self.select("App/Home.swift")
        self.assertEqual(chosen.kind, "whole")
        self.assertIn("the scheme App has no .xcscheme file", chosen.reason)
        self.assertIn("Shared", chosen.reason)
        self.write("App.xcodeproj/project.pbxproj", "// !$*UTF8*$!\n{ objects = { broken")
        chosen = self.select("App/Home.swift")
        self.assertEqual(chosen.kind, "whole")
        self.assertIn("App.xcodeproj/project.pbxproj could not be read", chosen.reason)

    def test_a_test_target_the_scheme_leaves_out_is_not_selected_and_is_named(self):
        # The scheme runs CoreTests only: an App change has no test there, and the selection says which
        # dependent test targets the scheme does not run.
        self.app(testables=("CoreTests",))
        chosen = self.select("App/Home.swift")
        self.assertEqual((chosen.kind, chosen.identifiers), ("none", []))
        self.assertIn("no test target run by", chosen.reason)
        self.assertIn("AppTests depends on the change and is not run by", " ".join(chosen.notes))
        # A testable the scheme marks skipped is not run either.
        self.app(skipped=("AppUITests",))
        self.assertEqual(self.select("App/Home.swift").identifiers, ["-only-testing:AppTests"])

    def test_the_scheme_s_default_test_plan_decides_which_targets_run(self):
        self.app(plan="App.xctestplan")
        self.write("App.xctestplan", json.dumps({"version": 1, "testTargets": [
            {"target": {"containerPath": "container:App.xcodeproj", "identifier": "X", "name": "AppTests"}},
            {"target": {"containerPath": "container:App.xcodeproj", "identifier": "Y", "name": "AppUITests"}, "enabled": False}]}))
        chosen = self.select("App/Home.swift")
        self.assertEqual(chosen.identifiers, ["-only-testing:AppTests"])
        self.assertIn("the test plan App.xctestplan", " ".join(chosen.notes))
        # A plan that cannot be read proves nothing.
        self.write("App.xctestplan", "{ not json")
        chosen = self.select("App/Home.swift")
        self.assertEqual(chosen.kind, "whole")
        self.assertIn("the test plan App.xctestplan could not be read", chosen.reason)

    def test_synchronized_folders_own_their_files_except_the_ones_a_target_leaves_out(self):
        # Xcode 16 projects list a folder, not each file. The folder's files belong to the target,
        # an exception set takes files out of it, and another target can take one file in.
        pbx = Pbx()
        sources = pbx.synced_folder("App")
        tests = pbx.synced_folder("AppTests")
        pbx.target("App", APP, synced=[sources])
        pbx.target("AppTests", UNIT, synced=[tests], host="App")
        pbx.target("Widget", APP)
        pbx.except_for(sources, "App", ["Debug/Preview.swift"])
        pbx.except_for(sources, "Widget", ["Shared/Model.swift"])
        self.write("App.xcodeproj/project.pbxproj", pbx.text())
        self.write(SCHEME_PATH, scheme_text(["AppTests"]))
        workspace = xcode_graph.Workspace(self.root)
        self.assertIsNone(workspace.problem)
        owners = lambda path: sorted(target["name"] for target in workspace.owners(path))   # noqa: E731
        self.assertEqual(owners("App/Screens/Home.swift"), ["App"])
        self.assertEqual(owners("App/Debug/Preview.swift"), [])
        self.assertEqual(owners("App/Shared/Model.swift"), ["App", "Widget"])
        self.assertEqual(owners("AppTests/HomeTests.swift"), ["AppTests"])
        self.assertEqual(self.select("App/Screens/Home.swift").identifiers, ["-only-testing:AppTests"])
        self.assertEqual(self.select("App/Debug/Preview.swift").kind, "whole")

    def test_the_same_target_name_in_two_projects_runs_the_whole_scheme(self):
        self.app()
        self.write("Tools/Tool.xcodeproj/project.pbxproj", app_project().text())
        chosen = self.select("App/Home.swift")
        self.assertEqual(chosen.kind, "whole")
        self.assertIn("two projects define a target named", chosen.reason)

    def test_a_project_in_a_subfolder_resolves_its_paths_from_that_folder(self):
        self.write("ios/App.xcodeproj/project.pbxproj", app_project().text())
        self.write("ios/App.xcodeproj/xcshareddata/xcschemes/App.xcscheme", scheme_text(["AppTests", "CoreTests"]))
        chosen = self.select("ios/Core/Money.swift")
        self.assertEqual(chosen.identifiers, ["-only-testing:AppTests", "-only-testing:CoreTests"])

    def test_xml_and_json_project_files_read_the_same(self):
        self.app()
        table = xcode_graph.read_plist(os.path.join(self.root, "App.xcodeproj/project.pbxproj"))
        import plistlib
        with open(os.path.join(self.root, "App.xcodeproj/project.pbxproj"), "wb") as handle:
            plistlib.dump(table, handle)
        self.assertEqual(self.select("App/Home.swift").identifiers, ["-only-testing:AppTests", "-only-testing:AppUITests"])
        self.write("App.xcodeproj/project.pbxproj", json.dumps(table))
        self.assertEqual(self.select("App/Home.swift").identifiers, ["-only-testing:AppTests", "-only-testing:AppUITests"])

    def test_quoted_names_comments_and_escapes_in_the_project_text(self):
        table = xcode_graph.parse_openstep('// !$*UTF8*$!\n{ a = "two words"; /* note */ b = (x, "y z",); "k k" = { n = "q\\"q"; }; d = <0fa0>; }')
        self.assertEqual(table, {"a": "two words", "b": ["x", "y z"], "k k": {"n": 'q"q'}, "d": "0fa0"})


class RanTests(unittest.TestCase):
    def test_swift_test_output_is_counted_and_an_output_with_no_count_is_unknown(self):
        self.assertEqual(xcode_graph.counted("Test Suite 'All tests' passed.\n\t Executed 12 tests, with 0 failures (0 unexpected)\n"
                                             "\t Executed 12 tests, with 0 failures\n"), 12)
        self.assertEqual(xcode_graph.counted("Executed 0 tests, with 0 failures\n􁁛  Test run with 5 tests passed after 0.1 seconds.\n"), 5)
        self.assertEqual(xcode_graph.counted("Executed 0 tests, with 0 failures (0 unexpected) in 0.000 seconds\n"), 0)
        self.assertIsNone(xcode_graph.counted("Build complete!\nerror: no tests found\n"))

    def test_a_result_bundle_s_count_leaves_skipped_tests_out(self):
        self.assertEqual(xcode_graph.executed_from_summary({"totalTestCount": 9, "skippedTests": 2, "passedTests": 7}), 7)
        self.assertEqual(xcode_graph.executed_from_summary({"passedTests": 3, "failedTests": 1}), 4)
        self.assertEqual(xcode_graph.executed_from_summary({"totalTestCount": 0}), 0)
        self.assertIsNone(xcode_graph.executed_from_summary({"title": "no counts"}))
        self.assertEqual(xcode_graph.executed_from_legacy({"metrics": {"_type": {}, "testsCount": {"_value": "4"}}}), 4)
        self.assertEqual(xcode_graph.executed_from_legacy({"metrics": {"_type": {}}}), 0)
        self.assertIsNone(xcode_graph.executed_from_legacy({"actions": {}}))

    def test_the_bundle_is_read_with_xcresulttool_and_an_unreadable_bundle_gives_no_number(self):
        stub_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, stub_dir, True)
        with open(os.path.join(stub_dir, "xcrun"), "w", encoding="utf-8") as handle:
            handle.write('#!/bin/sh\ncase "$*" in\n  *"test-results summary"*) [ -n "$STUB_RAN" ] && echo "{\\"totalTestCount\\": $STUB_RAN, \\"skippedTests\\": 0}" ;;\n'
                         "esac\n[ -n \"$STUB_RAN\" ]\n")
        os.chmod(os.path.join(stub_dir, "xcrun"), 0o755)
        script = os.path.join(os.path.dirname(HERE), "xcode_graph.py")
        env = clean_env(PATH=stub_dir + os.pathsep + os.environ.get("PATH", ""), STUB_RAN="6")
        done = subprocess.run([sys.executable, script, "ran", "--bundle", "x.xcresult"], capture_output=True, text=True, env=env)
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "6"))
        done = subprocess.run([sys.executable, script, "ran", "--bundle", "x.xcresult"], capture_output=True, text=True,
                              env=clean_env(PATH=env["PATH"], STUB_RAN=None))
        self.assertEqual((done.returncode, done.stdout.strip()), (1, ""))


class DescribeTests(Fixture):
    def test_describe_lists_targets_dependencies_and_what_the_scheme_leaves_out_and_writes_nothing(self):
        self.app(testables=("CoreTests", "AppTests"))
        before = sorted(os.listdir(self.root))
        text = "\n".join(xcode_graph.describe(self.root, "App"))
        self.assertIn("target App (code; 2 listed file(s) or folder(s)); depends on Core", text)
        self.assertIn("target AppUITests (UI tests", text)
        self.assertIn("scheme App runs: AppTests, CoreTests", text)
        self.assertIn("AppUITests is not run by this scheme", text)
        self.assertEqual(sorted(os.listdir(self.root)), before)
        self.assertIn("no .xcodeproj", "\n".join(xcode_graph.describe(tempfile.gettempdir() + "/no-such-coast-project")))


class XcodeHookTests(XcodeProjectCase):
    """The installed hook on an Xcode project, with an ``xcodebuild`` and an ``xcrun`` that record
    their arguments. STUB_RAN is the number of tests the result bundle reports (empty: unreadable)."""

    def test_the_finish_time_check_runs_the_tests_the_project_proves_and_prints_why(self):
        self.project.write("App/Home.swift", "import Foundation\nlet changed = 1\n")
        code, out = self.own("App/Home.swift")
        self.assertEqual(code, 0, out)
        self.assertIn("gate: tests — 1 changed file(s) in App; the test targets that depend on them: AppTests, AppUITests", out)
        (call,) = self.calls()
        self.assertIn("-only-testing:AppTests -only-testing:AppUITests", call)
        self.assertNotIn("CoreTests", call)
        self.assertIn("-scheme App", call)
        self.assertIn("tests: 4 test(s) ran (xcodebuild test)", out)
        self.assertIn("gate-time tests", out)
        self.assertNotIn("gate-no-tests", out)

    def test_a_shared_change_reaches_its_consumers_tests_and_a_test_file_runs_its_classes(self):
        self.project.write("Core/Money.swift", "import Foundation\nlet changed = 1\n")
        code, out = self.own("Core/Money.swift")
        self.assertEqual(code, 0, out)
        self.assertIn("-only-testing:AppTests -only-testing:AppUITests -only-testing:CoreTests", self.calls()[0])
        code, out = self.own("AppTests/HomeChecks.swift")
        self.assertEqual(code, 0, out)
        self.assertIn("-only-testing:AppTests/HomeScreenTests", self.calls()[0])
        self.assertNotIn("-only-testing:AppTests ", self.calls()[0] + " ")

    def test_a_generated_project_that_git_ignores_is_read_from_the_checkout(self):
        # XcodeGen and Tuist projects are generated and ignored. The reader takes the project on disk, tracked or not.
        self.project.write(".gitignore", ".build/\n*.xcodeproj\n")
        sh(self.project.path, "git", "rm", "-r", "-q", "--cached", "App.xcodeproj")
        self.project.commit("the project is generated, not committed")
        self.project.write("App/Home.swift", "import Foundation\nlet changed = 1\n")
        code, out = self.own("App/Home.swift")
        self.assertEqual(code, 0, out)
        self.assertIn("-only-testing:AppTests -only-testing:AppUITests", self.calls()[0])
        # The definition a generator reads is project configuration: a change to it runs the whole scheme.
        self.project.write("project.yml", "name: App\n")
        code, out = self.own("project.yml", "App/Home.swift")
        self.assertEqual(code, 0, out)
        self.assertIn("gate: tests — the whole scheme: project.yml is project configuration", out)
        self.assertNotIn("-only-testing", self.calls()[0])

    def test_an_unknown_mapping_runs_the_whole_scheme_and_says_why(self):
        self.project.write("App/New.swift", "import Foundation\n")
        code, out = self.own("App/New.swift")
        self.assertEqual(code, 0, out)
        self.assertIn("gate: tests — the whole scheme: App/New.swift is listed in no target of the project", out)
        (call,) = self.calls()
        self.assertNotIn("-only-testing", call)
        # So does a change to the project file, which the scope calls a change to everything.
        self.project.write("App.xcodeproj/project.pbxproj", self.project.read("App.xcodeproj/project.pbxproj") + "\n")
        code, out = self.own("App.xcodeproj/project.pbxproj", "App/Home.swift")
        self.assertEqual(code, 0, out)
        self.assertIn("gate: tests — the whole scheme:", out)
        self.assertNotIn("-only-testing", self.calls()[0])

    def test_selected_tests_that_ran_nothing_are_not_judged(self):
        self.project.write("App/Home.swift", "import Foundation\nlet changed = 1\n")
        code, out = self.own("App/Home.swift", STUB_RAN="0")
        self.assertIn("gate-no-tests xcodebuild test: the selected tests ran nothing", out)
        self.assertNotIn("test(s) ran", out)
        # The same when the result bundle cannot be read: a selection is never passed on trust.
        code, out = self.own("App/Home.swift", STUB_RAN="")
        self.assertIn("gate-no-tests xcodebuild test: how many of the selected tests ran could not be read", out)
        # own_checks.py turns either into a refused commit.
        sh(self.project.path, "git", "add", "-A")
        done = subprocess.run([sys.executable, os.path.join(self.project.path, ".coast-eng-standards/checks/own_checks.py"), "--staged"],
                              cwd=self.project.path, capture_output=True, text=True, env=self.env(STUB_RAN="0"))
        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertIn("FAIL pre-commit own-checks:0:not-judged", done.stdout + done.stderr)

    def test_a_change_no_test_target_depends_on_is_skipped_with_the_proof(self):
        self.project.write(SCHEME_PATH, scheme_text(["CoreTests"]))
        self.project.commit("the scheme runs Core's tests only")
        self.project.write("App/Home.swift", "import Foundation\nlet changed = 1\n")
        code, out = self.own("App/Home.swift")
        self.assertEqual(code, 0, out)
        self.assertIn("gate: tests SKIPPED — no test target run by App.xcodeproj/xcshareddata/xcschemes/App.xcscheme depends on what changed", out)
        self.assertIn("note: AppTests depends on the change and is not run by", out)
        self.assertEqual(self.calls(), [])

    def test_a_push_selects_the_same_way_and_a_whole_run_that_ran_nothing_fails(self):
        sh(self.project.path, "git", "update-ref", "refs/remotes/origin/main", "HEAD")
        base = sh(self.project.path, "git", "rev-parse", "HEAD")
        self.project.write("Core/Dates.swift", "import Foundation\nlet changed = 1\n")
        self.project.commit("a Core change")
        tip = sh(self.project.path, "git", "rev-parse", "HEAD")
        refs = f"refs/heads/main {tip} refs/heads/main {base}\n"
        code, out = self.project.hook("pre-push", "--seat", "tests", stdin=refs, env=self.env())
        self.assertEqual(code, 0, out)
        self.assertIn("the test targets that depend on them: AppTests, AppUITests, CoreTests", out)
        self.assertIn("-only-testing:AppTests -only-testing:AppUITests -only-testing:CoreTests", self.calls()[0])
        # In a push, selected tests that ran nothing are a failure, not a pass.
        os.remove(self.record)
        code, out = self.project.hook("pre-push", "--seat", "tests", stdin=refs, env=self.env(STUB_RAN="0"))
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL tests: the selected tests ran nothing (xcodebuild test)", out)
        # The whole battery takes the whole scheme; a whole run that ran nothing fails too.
        os.remove(self.record)
        code, out = self.project.hook("pre-push", "--full", "--seat", "tests", env=self.env())
        self.assertEqual(code, 0, out)
        self.assertNotIn("-only-testing", self.calls()[0])
        code, out = self.project.hook("pre-push", "--full", "--seat", "tests", env=self.env(STUB_RAN="0"))
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL tests: no tests ran in the whole suite", out)


if __name__ == "__main__":
    unittest.main()
