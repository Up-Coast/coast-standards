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
from test_hooks_and_adopt import Project, clean_env, sh  # noqa: E402

UNIT, UI = "com.apple.product-type.bundle.unit-test", "com.apple.product-type.bundle.ui-testing"
APP, FRAMEWORK = "com.apple.product-type.application", "com.apple.product-type.framework"


class Pbx:
    """Writes a project.pbxproj in Xcode's own text form from a short description of targets."""

    def __init__(self):
        self.lines, self.count, self.targets, self.groups, self.packages = [], 0, {}, [], []
        self.root_attributes = {}

    def new_id(self):
        self.count += 1
        return f"AA{self.count:022d}"

    def add(self, isa, body, identifier=None):
        identifier = identifier or self.new_id()
        self.lines.append(f"\t\t{identifier} /* {isa} */ = {{isa = {isa}; {body} }};")
        return identifier

    def file(self, path, tree='"<group>"'):
        return self.add("PBXFileReference", f'path = "{path}"; sourceTree = {tree};')

    def target(self, name, product_type, files=(), deps=(), links=(), settings="", synced=(), host=None, packages=()):
        """``files`` are paths from the project folder; ``deps`` and ``links`` name earlier targets."""
        build_files = []
        for path in files:
            reference = self.file(path, "SOURCE_ROOT")
            build_files.append(self.add("PBXBuildFile", f"fileRef = {reference};"))
        sources = self.add("PBXSourcesBuildPhase", f"files = ({', '.join(build_files)});")
        linked = [self.add("PBXBuildFile", f"fileRef = {self.targets[other]['product']};") for other in links]
        frameworks = self.add("PBXFrameworksBuildPhase", f"files = ({', '.join(linked)});")
        dependencies = []
        for other in deps:
            proxy = self.add("PBXContainerItemProxy", f'remoteInfo = "{other}"; proxyType = 1;')
            dependencies.append(self.add("PBXTargetDependency", f"target = {self.targets[other]['id']}; targetProxy = {proxy};"))
        configuration = self.add("XCBuildConfiguration", f"name = Debug; buildSettings = {{ {settings} }};")
        configurations = self.add("XCConfigurationList", f"buildConfigurations = ({configuration});")
        product = self.add("PBXFileReference", f'path = "{name}.product"; sourceTree = BUILT_PRODUCTS_DIR;')
        products = [self.add("XCSwiftPackageProductDependency", f"productName = {each};") for each in packages]
        identifier = self.new_id()
        self.add("PBXNativeTarget",
                 f'name = "{name}"; productType = "{product_type}"; buildPhases = ({sources}, {frameworks}); '
                 f"dependencies = ({', '.join(dependencies)}); buildConfigurationList = {configurations}; "
                 f"productReference = {product}; fileSystemSynchronizedGroups = ({', '.join(synced)}); "
                 f"packageProductDependencies = ({', '.join(products)});", identifier)
        self.targets[name] = {"id": identifier, "product": product}
        if host:
            self.root_attributes[identifier] = self.targets[host]["id"]
        return identifier

    def synced_folder(self, path, exceptions=()):
        """A folder Xcode 16 keeps in step with the disk. ``exceptions`` are (target id, [file names]) pairs
        added after the target exists, through ``except_for``."""
        identifier = self.new_id()
        self.groups.append([identifier, path, list(exceptions)])
        return identifier

    def except_for(self, folder, target_name, names):
        next(group for group in self.groups if group[0] == folder)[2].append((self.targets[target_name]["id"], names))

    def local_package(self, relative):
        self.packages.append(self.add("XCLocalSwiftPackageReference", f'relativePath = "{relative}";'))

    def text(self):
        for identifier, path, exceptions in self.groups:
            rules = [self.add("PBXFileSystemSynchronizedBuildFileExceptionSet",
                              f"target = {target}; membershipExceptions = ({', '.join(json.dumps(name) for name in names)});")
                     for target, names in exceptions]
            self.add("PBXFileSystemSynchronizedRootGroup",
                     f'path = "{path}"; sourceTree = "<group>"; exceptions = ({", ".join(rules)});', identifier)
        main_group = self.add("PBXGroup", f'children = ({", ".join(group[0] for group in self.groups)}); sourceTree = "<group>";')
        attributes = " ".join(f"{target} = {{ TestTargetID = {host}; }};" for target, host in self.root_attributes.items())
        root = self.add("PBXProject",
                        f"mainGroup = {main_group}; targets = ({', '.join(each['id'] for each in self.targets.values())}); "
                        f"attributes = {{ TargetAttributes = {{ {attributes} }}; }}; packageReferences = ({', '.join(self.packages)});")
        return ("// !$*UTF8*$!\n{\n\tarchiveVersion = 1;\n\tobjectVersion = 77;\n\tobjects = {\n"
                + "\n".join(self.lines) + f"\n\t}};\n\trootObject = {root} /* Project object */;\n}}\n")


def scheme_text(testables, plan=None, skipped=()):
    rows = "".join(
        f'<TestableReference skipped = "{"YES" if name in skipped else "NO"}"><BuildableReference BlueprintName = "{name}" '
        f'BuildableName = "{name}.xctest" ReferencedContainer = "container:App.xcodeproj"/></TestableReference>'
        for name in testables)
    plans = f'<TestPlans><TestPlanReference reference = "container:{plan}" default = "YES"/></TestPlans>' if plan else ""
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<Scheme version = "1.7"><BuildAction/>'
            f'<TestAction buildConfiguration = "Debug">{plans}<Testables>{rows}</Testables></TestAction></Scheme>\n')


TEST_FILE = "import XCTest\n@testable import {module}\n\nfinal class {name}: XCTestCase {{\n    func testIt() {{}}\n}}\n"
SCHEME_PATH = "App.xcodeproj/xcshareddata/xcschemes/App.xcscheme"


def app_project():
    """App (an app) uses Core (a framework). CoreTests tests Core; AppTests is hosted by App;
    AppUITests drives App; OtherTests depends on nothing here."""
    pbx = Pbx()
    pbx.target("Core", FRAMEWORK, files=["Core/Money.swift", "Core/Dates.swift"])
    pbx.target("App", APP, files=["App/Home.swift", "App/Widget.swift"], deps=["Core"], links=["Core"])
    pbx.target("CoreTests", UNIT, files=["CoreTests/MoneyChecks.swift"], deps=["Core"])
    pbx.target("AppTests", UNIT, files=["AppTests/HomeChecks.swift", "AppTests/Support.swift"], host="App")
    pbx.target("AppUITests", UI, files=["AppUITests/Flows.swift"], settings="TEST_TARGET_NAME = App;")
    pbx.target("OtherTests", UNIT, files=["OtherTests/WidgetTests.swift"])
    return pbx


class Fixture(unittest.TestCase):
    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)

    def write(self, relative, content):
        full = os.path.join(self.root, relative)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as handle:
            handle.write(content)

    def app(self, testables=("CoreTests", "AppTests", "AppUITests", "OtherTests"), **scheme):
        self.write("App.xcodeproj/project.pbxproj", app_project().text())
        self.write(SCHEME_PATH, scheme_text(testables, **scheme))
        for path in ("Core/Money.swift", "Core/Dates.swift", "App/Home.swift", "App/Widget.swift"):
            self.write(path, "import Foundation\n")
        self.write("CoreTests/MoneyChecks.swift", TEST_FILE.format(name="MoneyRoundingTests", module="Core"))
        self.write("AppTests/HomeChecks.swift", TEST_FILE.format(name="HomeScreenTests", module="App"))
        self.write("AppTests/Support.swift", "import XCTest\nfunc makeHome() {}\n")
        self.write("AppUITests/Flows.swift", TEST_FILE.format(name="SignInFlowTests", module="Foundation"))
        self.write("OtherTests/WidgetTests.swift", TEST_FILE.format(name="WidgetTests", module="Foundation"))

    def select(self, *paths, scheme="App"):
        return xcode_graph.select(self.root, scheme, list(paths))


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


class XcodeHookTests(unittest.TestCase):
    """The installed hook on an Xcode project, with an ``xcodebuild`` and an ``xcrun`` that record
    their arguments. STUB_RAN is the number of tests the result bundle reports (empty: unreadable)."""

    def setUp(self):
        self.project = Project()
        self.addCleanup(self.project.cleanup)
        os.remove(os.path.join(self.project.path, "Package.swift"))
        shutil.rmtree(os.path.join(self.project.path, "Sources"))
        fixture = Fixture("app")
        fixture.root = self.project.path
        fixture.app(testables=("CoreTests", "AppTests", "AppUITests"))
        self.project.commit("an Xcode app")
        code, out = self.project.adopt()
        self.assertEqual(code, 0, out)
        self.project.write(".coast-eng-standards/xcode-scheme", "App\n")
        config = json.loads(self.project.read(".coast-eng-standards/config.json"))
        # The formatter and the linter are not what these tests are about, and a Linux runner has neither.
        config.setdefault("own_checks", {})["off"] = ["format", "lint"]
        self.project.write(".coast-eng-standards/config.json", json.dumps(config))
        self.project.commit("adopted")
        stub_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, stub_dir, True)
        self.record = os.path.join(stub_dir, "calls.txt")
        with open(os.path.join(stub_dir, "xcodebuild"), "w", encoding="utf-8") as handle:
            handle.write("#!/bin/sh\necho \"xcodebuild $*\" >> " + json.dumps(self.record) + "\n"
                         "if [ \"$1\" = -list ]; then echo '{\"project\": {\"targets\": [\"App\", \"AppTests\"]}}'; fi\n"
                         "exit \"${STUB_EXIT:-0}\"\n")
        with open(os.path.join(stub_dir, "xcrun"), "w", encoding="utf-8") as handle:
            handle.write("#!/bin/sh\ncase \"$*\" in\n"
                         "  *simctl*) echo '{\"devices\": {\"com.apple.CoreSimulator.SimRuntime.iOS-18-2\": "
                         "[{\"name\": \"iPhone 16\", \"udid\": \"UDID-16\", \"isAvailable\": true}]}}' ;;\n"
                         "  *'test-results summary'*) [ -n \"$STUB_RAN\" ] || exit 1; "
                         "echo \"{\\\"totalTestCount\\\": $STUB_RAN, \\\"skippedTests\\\": 0}\" ;;\n"
                         "  *) exit 1 ;;\nesac\n")
        for name in ("xcodebuild", "xcrun"):
            os.chmod(os.path.join(stub_dir, name), 0o755)
        self.path = stub_dir + os.pathsep + os.environ.get("PATH", "")

    def env(self, **overrides):
        return clean_env(PATH=self.path, **{"STUB_RAN": "4", **overrides})

    def calls(self):
        if not os.path.exists(self.record):
            return []
        with open(self.record, encoding="utf-8") as handle:
            return [line for line in handle.read().splitlines() if " test " in line + " "]

    def own(self, *paths, **overrides):
        listing = os.path.join(self.project.path, ".git", "own-listing")
        with open(listing, "w", encoding="utf-8") as handle:
            handle.write("".join(path + "\n" for path in paths))
        if os.path.exists(self.record):
            os.remove(self.record)
        return self.project.hook("pre-push", "--own", listing, env=self.env(**overrides))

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
