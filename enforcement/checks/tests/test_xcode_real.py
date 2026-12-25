"""The Xcode readers against the real tools, on a throwaway package (macOS with Xcode only).

Every other Xcode test runs recording stand-ins for ``xcodebuild`` and ``xcrun``, so it proves
what the hooks ask for and not that the real tools answer in the form the readers expect. This
file builds a disposable Swift package in a temp folder and runs the real tools on it:

- the result bundle of a whole ``xcodebuild test`` run, of a selected run and of a selection that
  names no test is counted by ``xcode_graph.ran``;
- the output of a whole and a filtered ``swift test`` run is counted by ``xcode_graph.counted``;
- ``xcode_destination.py`` reads the machine's real simulator list, and leaves every simulator
  as it found it.

It is skipped where Xcode is not installed (Linux, a Mac with the command line tools alone). On
a machine that has Xcode, a tool that will not run is a failure, never a skip.

Run from the repo root:  python3 tools/run_tests.py test_xcode_real
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

CHECKS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, CHECKS_DIR)

import xcode_graph  # noqa: E402

PACKAGE = """// swift-tools-version:5.9
import PackageDescription

let package = Package(
    name: "Throwaway",
    platforms: [.macOS(.v13)],
    products: [.library(name: "Throwaway", targets: ["Throwaway"])],
    targets: [
        .target(name: "Throwaway"),
        .testTarget(name: "ThrowawayTests", dependencies: ["Throwaway"]),
    ]
)
"""
SOURCE = "public func doubled(_ value: Int) -> Int { value * 2 }\n"
TESTS = """import XCTest
@testable import Throwaway

final class ThrowawayTests: XCTestCase {
    func testOne() { XCTAssertEqual(doubled(1), 2) }
    func testTwo() { XCTAssertEqual(doubled(2), 4) }
}
"""
MINUTES = 60


def has_xcode():
    """Whether this machine has a full Xcode the tools can run from."""
    if sys.platform != "darwin" or not shutil.which("xcodebuild"):
        return False
    try:
        return subprocess.run(["xcodebuild", "-version"], capture_output=True, text=True, timeout=2 * MINUTES).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


@unittest.skipUnless(has_xcode(), "needs macOS with Xcode installed")
class RealXcodeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = os.path.realpath(tempfile.mkdtemp(prefix="coast-eng-standards-real-xcode-"))
        cls.addClassCleanup(shutil.rmtree, cls.root, True)
        cls.package = os.path.join(cls.root, "Throwaway")
        for relative, text in (("Package.swift", PACKAGE), ("Sources/Throwaway/Throwaway.swift", SOURCE),
                               ("Tests/ThrowawayTests/ThrowawayTests.swift", TESTS)):
            full = os.path.join(cls.package, relative)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8") as handle:
                handle.write(text)

    def run_tool(self, *command, cwd=None):
        done = subprocess.run(command, cwd=cwd or self.package, capture_output=True, text=True, timeout=20 * MINUTES)
        return done.returncode, done.stdout + done.stderr

    def scheme(self):
        status, out = self.run_tool("xcodebuild", "-list", "-json")
        self.assertEqual(status, 0, out)
        # xcodebuild writes notes after the table; read the first JSON value and leave the rest.
        table, _end = json.JSONDecoder().raw_decode(out[out.index("{"):])
        schemes = (table.get("workspace") or table.get("project") or {}).get("schemes") or []
        self.assertTrue(schemes, out)
        return "Throwaway" if "Throwaway" in schemes else schemes[0]

    def xcodebuild_test(self, name, *selection):
        bundle = os.path.join(self.root, name + ".xcresult")
        status, out = self.run_tool("xcodebuild", "test", "-scheme", self.scheme(), "-destination", "platform=macOS",
                                    "-derivedDataPath", os.path.join(self.root, "derived"), "-resultBundlePath", bundle, *selection)
        return status, out, bundle

    def test_a_real_result_bundle_is_counted_for_a_whole_and_a_selected_run(self):
        status, out, bundle = self.xcodebuild_test("whole")
        self.assertEqual(status, 0, out[-4000:])
        self.assertEqual(xcode_graph.ran(bundle), 2, "the whole run executed both tests")
        status, out, bundle = self.xcodebuild_test("selected", "-only-testing:ThrowawayTests/ThrowawayTests/testOne")
        self.assertEqual(status, 0, out[-4000:])
        self.assertEqual(xcode_graph.ran(bundle), 1, "the selected run executed the one test it named")
        # A selection that names no test must never read as tests having run, whatever xcodebuild's exit status.
        status, out, bundle = self.xcodebuild_test("nothing", "-only-testing:ThrowawayTests/NoSuchTests")
        self.assertIn(xcode_graph.ran(bundle), (0, None), out[-4000:])

    def test_real_swift_test_output_is_counted(self):
        status, out = self.run_tool("swift", "test")
        self.assertEqual(status, 0, out[-4000:])
        self.assertEqual(xcode_graph.counted(out), 2, out[-4000:])
        status, out = self.run_tool("swift", "test", "--filter", "ThrowawayTests.ThrowawayTests/testOne")
        self.assertEqual(status, 0, out[-4000:])
        self.assertEqual(xcode_graph.counted(out), 1, out[-4000:])
        status, out = self.run_tool("swift", "test", "--filter", "NoSuchTests")
        self.assertIn(xcode_graph.counted(out), (0, None), out[-4000:])

    def test_a_real_package_built_with_its_tests_then_tested_without_building(self):
        # Criterion: the finish-time check's two commands run the selected tests and compile nothing in the second.
        status, out = self.run_tool("swift", "build", "--build-tests")
        self.assertEqual(status, 0, out[-4000:])
        status, out = self.run_tool("swift", "test", "--skip-build", "--filter", "ThrowawayTests.ThrowawayTests/testOne")
        self.assertEqual(status, 0, out[-4000:])
        self.assertEqual(xcode_graph.counted(out), 1, out[-4000:])
        self.assertNotIn("Compiling", out)

    def test_the_real_simulator_list_is_read_and_no_simulator_is_touched(self):
        def simulators():
            status, out = self.run_tool("xcrun", "simctl", "list", "devices", "-j", cwd=self.root)
            self.assertEqual(status, 0, out)
            table, _end = json.JSONDecoder().raw_decode(out[out.index("{"):])
            return {device["udid"]: device.get("state") for devices in table["devices"].values() for device in devices}

        before = simulators()
        chooser = os.path.join(CHECKS_DIR, "xcode_destination.py")
        status, out = self.run_tool(sys.executable, chooser, "choose", "--platform", "ios", cwd=self.root)
        self.assertEqual(status, 0, out)
        values = dict(line.split("=", 1) for line in out.splitlines() if "=" in line and line.startswith("xcode_destination"))
        # `guess` means the list could not be read. With Xcode installed, that is a reader that does not fit the real tool.
        self.assertIn(values["xcode_destination_how"].strip("'\""), ("automatic", "mac"), out)
        if "automatic" in values["xcode_destination_how"]:
            self.assertIn("platform=iOS Simulator,id=", values["xcode_destination"])
        status, out = self.run_tool(sys.executable, chooser, "list", cwd=self.root)
        self.assertEqual(status, 0, out)
        self.assertNotIn("could not be read", out)
        self.assertEqual(simulators(), before, "choosing and listing changed a simulator")


if __name__ == "__main__":
    unittest.main()
