"""Xcode project fixtures for the tests: project files written as text, and an adopted Xcode
project with an ``xcodebuild`` and an ``xcrun`` that record what they were asked. No test lives here.
"""

import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True

import xcode_graph  # noqa: E402
from test_hooks_and_adopt import Project, clean_env  # noqa: E402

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


ONE_IPHONE = {"devices": {"com.apple.CoreSimulator.SimRuntime.iOS-18-2": [
    {"name": "iPhone 16", "udid": "11111111-2222-3333-4444-555555555555", "isAvailable": True,
     "deviceTypeIdentifier": "com.apple.CoreSimulator.SimDeviceType.iPhone-16"}]}}

XCODEBUILD_STUB = """#!/usr/bin/env python3
import os, sys, time
args = sys.argv[1:]
def note(text):
    with open(RECORD, "a", encoding="utf-8") as handle:
        handle.write(text + "\\n")
note("xcodebuild " + " ".join(args))
if args[:1] == ["-list"]:
    print('{"project": {"targets": ["App", "AppTests"]}}')
    sys.exit(0)
destination = args[args.index("-destination") + 1] if "-destination" in args else ""
if "build-for-testing" in args and os.environ.get("STUB_NO_DEVICE") and "Simulator" in destination:
    print("xcodebuild: error: Unable to find a device matching the provided destination specifier")
    sys.exit(70)
if "test" in args or "test-without-building" in args:
    note(f"start {time.time()} {destination}")
    time.sleep(float(os.environ.get("STUB_SLEEP") or 0))
    note(f"end {time.time()} {destination}")
    if os.environ.get("STUB_NO_DEVICE") and "Simulator" in destination:
        print("xcodebuild: error: Unable to find a device matching the provided destination specifier")
        sys.exit(70)
sys.exit(int(os.environ.get("STUB_EXIT") or 0))
"""

XCRUN_STUB = """#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
with open(RECORD, "a", encoding="utf-8") as handle:
    handle.write("xcrun " + " ".join(args) + "\\n")
if args[:1] == ["simctl"]:
    listing = os.environ.get("STUB_SIMCTL") or ""
    if listing == "broken":
        sys.exit(1)
    if listing:
        with open(listing, encoding="utf-8") as handle:
            print(handle.read())
    else:
        print(DEFAULT)
    sys.exit(0)
if "test-results" in args and "summary" in args and os.environ.get("STUB_RAN"):
    print(json.dumps({"totalTestCount": int(os.environ["STUB_RAN"]), "skippedTests": 0}))
    sys.exit(0)
sys.exit(1)
"""


def xcode_stubs(case):
    """A folder with the two recording tools, removed with the test; returns ``(folder, the calls file)``.
    STUB_RAN: the tests the result bundle reports (empty: unreadable). STUB_SIMCTL: a file with the
    ``simctl list`` JSON (``broken``: the command fails). STUB_SLEEP: seconds a test run takes.
    STUB_NO_DEVICE: a test run on a simulator fails as xcodebuild does when it finds no such device."""
    stub_dir = tempfile.mkdtemp()
    case.addCleanup(shutil.rmtree, stub_dir, True)
    record = os.path.join(stub_dir, "calls.txt")
    for name, body in (("xcodebuild", XCODEBUILD_STUB), ("xcrun", XCRUN_STUB)):
        with open(os.path.join(stub_dir, name), "w", encoding="utf-8") as handle:
            handle.write(body.replace("RECORD", json.dumps(record)).replace("DEFAULT", repr(json.dumps(ONE_IPHONE))))
        os.chmod(os.path.join(stub_dir, name), 0o755)
    return stub_dir, record


def write_simulators(case, runtimes):
    """A ``simctl list devices available -j`` file: ``{"iOS-18-2": [(name, udid), …]}``."""
    table = {"devices": {f"com.apple.CoreSimulator.SimRuntime.{runtime}": [
        {"name": name, "udid": udid, "isAvailable": True, "state": "Shutdown",
         "deviceTypeIdentifier": "com.apple.CoreSimulator.SimDeviceType." + name.replace(" ", "-")}
        for name, udid in devices] for runtime, devices in runtimes.items()}}
    handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
    json.dump(table, handle)
    handle.close()
    case.addCleanup(os.remove, handle.name)
    return handle.name


class XcodeProjectCase(unittest.TestCase):
    """An adopted Xcode project (the app of ``app_project``), with the recording tools on PATH."""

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
        stub_dir, self.record = xcode_stubs(self)
        self.path = stub_dir + os.pathsep + os.environ.get("PATH", "")

    def env(self, **overrides):
        return clean_env(PATH=self.path, **{"STUB_RAN": "4", **overrides})

    def calls(self):
        if not os.path.exists(self.record):
            return []
        with open(self.record, encoding="utf-8") as handle:
            return [line for line in handle.read().splitlines() if line.startswith(("xcodebuild test ", "xcodebuild test-without-building "))]

    def own(self, *paths, **overrides):
        listing = os.path.join(self.project.path, ".git", "own-listing")
        with open(listing, "w", encoding="utf-8") as handle:
            handle.write("".join(path + "\n" for path in paths))
        if os.path.exists(self.record):
            os.remove(self.record)
        return self.project.hook("pre-push", "--own", listing, env=self.env(**overrides))
