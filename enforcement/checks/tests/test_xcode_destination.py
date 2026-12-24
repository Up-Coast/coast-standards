"""Which simulator an Xcode project's tests run on (xcode_destination.py), with a recording
``xcrun`` and ``xcodebuild``. Nothing here needs Xcode, and nothing here touches a real simulator.
"""

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True

from test_hooks_and_adopt import clean_env, sh  # noqa: E402
from xcode_fixture import (APP, UNIT, Pbx, SCHEME_PATH, XcodeProjectCase, scheme_text, write_simulators,  # noqa: E402
                           xcode_stubs)

SCRIPT = os.path.join(os.path.dirname(HERE), "xcode_destination.py")
VARIABLE = "COAST_STANDARDS_XCODE_DESTINATION"
GIT_KEY = "coast-eng-standards.xcode-destination"


def udid(number):
    return f"{number:08d}-AAAA-BBBB-CCCC-{number:012d}"


# Three iOS runtimes with an "iPhone 16" on each, a Pro Max on the two newest, one iPad, one Apple TV.
RUNTIMES = {
    "iOS-17-5": [("iPhone 15", udid(1)), ("iPhone 16", udid(2))],
    "iOS-18-2": [("iPhone 16", udid(3)), ("iPhone 16 Pro Max", udid(4)), ("iPad Air", udid(5))],
    "iOS-26-0": [("iPhone 16", udid(6)), ("iPhone 17 Pro Max", udid(7)), ("iPhone 17", udid(8))],
    "tvOS-18-2": [("Apple TV", udid(9))],
}


class ChooserCase(unittest.TestCase):
    """A git repository with an Xcode project in it, and the recording tools on PATH."""

    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        sh(self.root, "git", "init", "-q", "-b", "main")
        stub_dir, self.record = xcode_stubs(self)
        self.path = stub_dir + os.pathsep + os.environ.get("PATH", "")
        self.simulators = write_simulators(self, RUNTIMES)

    def project(self, deployment=None, families=None):
        settings = "".join(f"{key} = {value};" for key, value in (("IPHONEOS_DEPLOYMENT_TARGET", deployment),
                                                                  ("TARGETED_DEVICE_FAMILY", families)) if value)
        pbx = Pbx()
        pbx.target("App", APP, files=["App/Home.swift"], settings=settings)
        pbx.target("AppTests", UNIT, files=["AppTests/HomeChecks.swift"], host="App")
        for path, text in (("App.xcodeproj/project.pbxproj", pbx.text()), (SCHEME_PATH, scheme_text(["AppTests"]))):
            os.makedirs(os.path.dirname(os.path.join(self.root, path)), exist_ok=True)
            with open(os.path.join(self.root, path), "w", encoding="utf-8") as handle:
                handle.write(text)

    def run_script(self, *args, choice=None, **env):
        env = clean_env(PATH=self.path, **{"STUB_SIMCTL": self.simulators, VARIABLE: choice, **env})
        return subprocess.run([sys.executable, SCRIPT, *args], cwd=self.root, capture_output=True, text=True, env=env)

    def choose(self, choice=None, platform="ios", **env):
        done = self.run_script("choose", "--platform", platform, "--scheme", "App", choice=choice, **env)
        values = {}
        for line in done.stdout.splitlines():
            key, _, value = line.partition("=")
            values[key] = subprocess.run(["sh", "-c", f"printf %s {value}"], capture_output=True, text=True).stdout
        return done, values

    def chosen(self, choice=None, **env):
        done, values = self.choose(choice, **env)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return values

    def refused(self, choice, **env):
        done, values = self.choose(choice, **env)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertEqual(values, {}, "a refused choice names no destination at all")
        self.assertIn("FAIL tests xcode-destination:0:not-usable:", done.stderr)
        self.assertIn("The tests did not run on any other device.", done.stderr)
        return done.stderr


class AutomaticTests(ChooserCase):
    def test_with_no_choice_the_newest_compatible_iphone_is_chosen_the_same_way_every_time_and_reported(self):
        values = self.chosen()
        self.assertEqual(values["xcode_destination"], f"platform=iOS Simulator,id={udid(7)}")
        self.assertEqual(values["xcode_destination_how"], "automatic")
        self.assertEqual(values["xcode_destination_lock"], udid(7))
        self.assertIn(f"iPhone 17 Pro Max (iOS 26.0, id={udid(7)}), chosen automatically", values["xcode_destination_words"])
        self.assertIn(VARIABLE, values["xcode_destination_words"])
        # The same answer whatever order simctl lists the runtimes and devices in.
        self.simulators = write_simulators(self, {key: list(reversed(RUNTIMES[key])) for key in reversed(list(RUNTIMES))})
        self.assertEqual(self.chosen()["xcode_destination"], f"platform=iOS Simulator,id={udid(7)}")
        self.assertNotIn("already booted", values["xcode_destination_words"])
        # Two devices with one name on one runtime: the id breaks the tie, so the answer is still one device.
        self.simulators = write_simulators(self, {"iOS-18-2": [("iPhone 16", udid(31)), ("iPhone 16", udid(30))]})
        self.assertEqual(self.chosen()["xcode_destination"], f"platform=iOS Simulator,id={udid(31)}")

    def test_an_automatic_choice_that_is_already_booted_says_so(self):
        # Who booted it cannot be known. The choice stays the same device, and the line warns the reader.
        with open(self.simulators, encoding="utf-8") as handle:
            table = json.load(handle)
        for device in table["devices"]["com.apple.CoreSimulator.SimRuntime.iOS-26-0"]:
            device["state"] = "Booted"
        with open(self.simulators, "w", encoding="utf-8") as handle:
            json.dump(table, handle)
        values = self.chosen()
        self.assertEqual(values["xcode_destination"], f"platform=iOS Simulator,id={udid(7)}")
        self.assertIn("It is already booted: if another session is using it, choose another simulator", values["xcode_destination_words"])

    def test_the_deployment_target_and_the_device_family_limit_the_automatic_choice(self):
        # An iPad-only app: the iPad, although iPhones are on newer runtimes.
        self.project(deployment="18.0", families="2")
        self.assertEqual(self.chosen()["xcode_destination"], f"platform=iOS Simulator,id={udid(5)}")
        # A deployment target above every runtime: no simulator can run the tests.
        self.project(deployment="27.0")
        values = self.chosen()
        self.assertEqual(values["xcode_destination_how"], "mac")
        self.assertIn("iOS runtime at or above 27.0", values["xcode_destination_words"])

    def test_with_no_simulator_the_tests_go_to_the_mac_and_say_so(self):
        self.simulators = write_simulators(self, {"tvOS-18-2": [("Apple TV", udid(9))]})
        values = self.chosen()
        self.assertEqual(values["xcode_destination"], "platform=macOS,variant=Designed for [iPad,iPhone]")
        self.assertEqual((values["xcode_destination_how"], values["xcode_destination_lock"]), ("mac", ""))
        self.assertIn("no available simulator can run this project's tests", values["xcode_destination_words"])

    def test_an_unreadable_simulator_list_leaves_the_device_to_xcodebuild(self):
        values = self.chosen(STUB_SIMCTL="broken")
        self.assertEqual((values["xcode_destination"], values["xcode_destination_how"]),
                         ("platform=iOS Simulator,name=iPhone 16", "guess"))

    def test_a_macos_project_runs_on_the_mac_whatever_is_chosen(self):
        done, values = self.choose(platform="macos")
        self.assertEqual((values["xcode_destination"], values["xcode_destination_how"], values["xcode_destination_lock"]),
                         ("platform=macOS", "native", ""))
        done, values = self.choose("name=iPhone 17", platform="macos")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(values["xcode_destination"], "platform=macOS")
        self.assertIn("is not used: a macOS project's tests run on this Mac", values["xcode_destination_words"])
        self.assertFalse(os.path.exists(self.record), "a macOS project asks nothing of the simulators: no tool was called")


class ExplicitTests(ChooserCase):
    def test_an_explicit_non_max_choice_is_the_destination(self):
        # The automatic choice here is the iPhone 17 Pro Max; the builder's own choice wins.
        for choice in ("name=iPhone 17", "iPhone 17", "iphone 17", f"id={udid(8)}", udid(8), udid(8).lower(),
                       "platform=iOS Simulator,name=iPhone 17,OS=26.0", "name=iPhone 17,OS=26"):
            values = self.chosen(choice)
            self.assertEqual(values["xcode_destination"], f"platform=iOS Simulator,id={udid(8)}", choice)
            self.assertEqual((values["xcode_destination_how"], values["xcode_destination_lock"]), ("explicit", udid(8)))
            self.assertIn(f"iPhone 17 (iOS 26.0, id={udid(8)}), chosen by the environment variable {VARIABLE}",
                          values["xcode_destination_words"])

    def test_a_clone_s_own_git_setting_chooses_and_the_environment_wins_over_it(self):
        sh(self.root, "git", "config", "--local", GIT_KEY, "name=iPhone 15")
        values = self.chosen()
        self.assertEqual(values["xcode_destination"], f"platform=iOS Simulator,id={udid(1)}")
        self.assertIn(f"chosen by git config {GIT_KEY}", values["xcode_destination_words"])
        self.assertEqual(self.chosen("name=iPhone 17")["xcode_destination"], f"platform=iOS Simulator,id={udid(8)}")
        # The setting is in .git/config, which no commit can carry.
        self.assertEqual(sh(self.root, "git", "status", "--porcelain"), "")

    def test_an_ambiguous_name_is_refused_with_the_ids_and_one_more_word_settles_it(self):
        words = self.refused("name=iPhone 16")
        self.assertIn("3 available simulators are named 'iPhone 16', so the name is ambiguous", words)
        for number in (2, 3, 6):
            self.assertIn(f"id={udid(number)}", words)
        self.assertIn("add ,OS=<version>", words)
        self.assertEqual(self.chosen("name=iPhone 16,OS=18.2")["xcode_destination"], f"platform=iOS Simulator,id={udid(3)}")
        # Only the compatible ones count: with a deployment target of 26, one iPhone 16 is left.
        self.project(deployment="26.0")
        self.assertEqual(self.chosen("name=iPhone 16")["xcode_destination"], f"platform=iOS Simulator,id={udid(6)}")

    def test_a_missing_destination_is_refused_with_the_simulators_that_would_work(self):
        self.project(deployment="18.0")
        for choice, reason in (("name=iPhone 99", "no available simulator is named 'iPhone 99'"),
                               (f"id={udid(77)}", f"no available simulator has the id {udid(77)}"),
                               ("name=iPhone 16,OS=19", "no available simulator named 'iPhone 16' runs OS 19"),
                               ("name=iPhone 16 Pro", "no available simulator is named 'iPhone 16 Pro'")):
            words = self.refused(choice)
            self.assertIn(reason, words)
            self.assertIn("Simulators this project can use:", words)
            self.assertIn(f"iPhone 17 (iOS 26.0, id={udid(8)})", words)
            self.assertNotIn("iPhone 15", words, "below the deployment target: not offered")
            self.assertNotIn("Apple TV", words)
            self.assertIn(f"{VARIABLE}='id=<UDID>'", words)
            self.assertIn(f"git config --unset {GIT_KEY}", words)

    def test_an_incompatible_choice_is_refused_with_the_reason(self):
        self.project(deployment="18.0", families="1")
        self.assertIn("its runtime is iOS 17.5, older than the app's deployment target 18.0", self.refused("name=iPhone 15"))
        self.assertIn("it runs tvOS, and this is an iOS app", self.refused(f"id={udid(9)}"))
        self.assertIn("it is an iPad, and the app is built for iPhone only", self.refused("name=iPad Air"))

    def test_a_value_that_names_no_simulator_is_refused(self):
        for choice, reason in (("platform=macOS", "it names the platform 'macOS'; the choice is one iOS simulator"),
                               ("name=iPhone 17,arch=arm64", "it has the key 'arch'"),
                               ("OS=18.2", "it names no simulator"),
                               (f"id={udid(8)},OS=26.0", "an id names one simulator alone")):
            self.assertIn(reason, self.refused(choice))

    def test_an_explicit_choice_never_falls_back(self):
        # No simulator at all, and a list that cannot be read: the automatic choice has an answer for
        # both, and an explicit choice has none.
        self.assertIn("No available simulator can run this project's tests.",
                      self.refused("name=iPhone 17", STUB_SIMCTL=write_simulators(self, {})))
        self.assertIn("the simulator list could not be read", self.refused("name=iPhone 17", STUB_SIMCTL="broken"))

    def test_an_unread_deployment_target_is_said(self):
        # No project file here: the version is xcodebuild's to judge, and the line says so.
        self.assertIn("the deployment target was not read from the project", self.chosen("name=iPhone 15")["xcode_destination_words"])
        self.project(deployment="17.0")
        self.assertNotIn("was not read", self.chosen("name=iPhone 15")["xcode_destination_words"])

    def test_list_prints_what_can_be_chosen_and_changes_nothing(self):
        self.project(deployment="18.0")
        before = sh(self.root, "git", "status", "--porcelain")
        done = self.run_script("list", "--scheme", "App")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(f"iPhone 16 (iOS 18.2, id={udid(3)})", done.stdout)
        self.assertIn(f"not usable: iPhone 15 (iOS 17.5, id={udid(1)}): its runtime is iOS 17.5, older than", done.stdout)
        self.assertEqual(sh(self.root, "git", "status", "--porcelain"), before)
        with open(self.record, encoding="utf-8") as handle:
            self.assertEqual({line for line in handle.read().splitlines() if line.startswith("xcrun")},
                             {"xcrun simctl list devices available -j"})


class LockTests(ChooserCase):
    def hold(self, device, seconds, log):
        """One ``locked`` run that writes when it started and ended."""
        script = ("import sys, time\nwith open(sys.argv[1], 'a') as log:\n    log.write(f'start {sys.argv[2]} {time.time()}\\n')\n"
                  "time.sleep(float(sys.argv[3]))\nwith open(sys.argv[1], 'a') as log:\n    log.write(f'end {sys.argv[2]} {time.time()}\\n')\n")
        return subprocess.Popen([sys.executable, SCRIPT, "locked", device, "--", sys.executable, "-c", script, log, device, str(seconds)],
                                cwd=self.root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=clean_env(PATH=self.path))

    def events(self, log):
        with open(log, encoding="utf-8") as handle:
            return [(kind, device, float(when)) for kind, device, when in (line.split() for line in handle)]

    def test_two_runs_on_one_simulator_take_turns_and_two_simulators_run_together(self):
        log = os.path.join(self.root, "turns.log")
        device, other = udid(101), udid(102)
        first = self.hold(device, 1.5, log)
        time.sleep(0.5)
        second = self.hold(device, 0.2, log)
        third = self.hold(other, 0.2, log)
        outputs = [run.communicate(timeout=60)[0] for run in (first, second, third)]
        self.assertEqual([run.returncode for run in (first, second, third)], [0, 0, 0], outputs)
        events = self.events(log)
        same = [(kind, when) for kind, name, when in events if name == device]
        self.assertEqual([kind for kind, _when in same], ["start", "end", "start", "end"], "the second run waited for the first")
        self.assertIn(f"waiting for the simulator {device}: another test run on this machine (pid {first.pid}) is using it", outputs[1])
        first_end = same[1][1]
        other_start = next(when for kind, name, when in events if name == other and kind == "start")
        self.assertLess(other_start, first_end, "another simulator is not held up")
        self.assertFalse(os.path.exists(os.path.join(tempfile.gettempdir(), f"coast-eng-standards-simulator-{device}.lock")))

    def test_the_command_s_status_is_the_result_and_a_dead_holder_s_lock_is_broken(self):
        device = udid(103)
        lock = os.path.join(tempfile.gettempdir(), f"coast-eng-standards-simulator-{device}.lock")
        self.addCleanup(shutil.rmtree, lock, True)
        os.mkdir(lock)
        finished = subprocess.Popen([sys.executable, "-c", "pass"])
        finished.wait()
        with open(os.path.join(lock, "pid"), "w", encoding="utf-8") as handle:
            handle.write(str(finished.pid))
        done = self.run_script("locked", device, "--", sys.executable, "-c", "import sys; sys.exit(7)")
        self.assertEqual(done.returncode, 7, done.stdout + done.stderr)
        self.assertFalse(os.path.exists(lock))
        done = self.run_script("locked", device, "--", "no-such-coast-command")
        self.assertEqual(done.returncode, 127)
        self.assertIn("FAIL tests no-such-coast-command:0:not-started", done.stderr)

    def test_a_stopped_run_stops_its_command_and_gives_the_simulator_back(self):
        device = udid(104)
        lock = os.path.join(tempfile.gettempdir(), f"coast-eng-standards-simulator-{device}.lock")
        run = self.hold(device, 60, os.path.join(self.root, "stopped.log"))
        deadline = time.time() + 20
        while not os.path.exists(os.path.join(lock, "pid")) and time.time() < deadline:
            time.sleep(0.05)
        self.assertTrue(os.path.exists(lock))
        run.send_signal(signal.SIGTERM)
        run.communicate(timeout=30)
        self.assertNotEqual(run.returncode, 0)
        self.assertFalse(os.path.exists(lock), "the next run does not wait on a stopped one")


class DestinationHookTests(XcodeProjectCase):
    """The installed hook with a builder's own choice of simulator."""

    def setUp(self):
        super().setUp()
        self.simulators = write_simulators(self, RUNTIMES)
        self.project.write("App/Home.swift", "import Foundation\nlet changed = 1\n")

    def env(self, **overrides):
        return super().env(**{"STUB_SIMCTL": self.simulators, **overrides})

    def tool_calls(self, prefix):
        with open(self.record, encoding="utf-8") as handle:
            return [line for line in handle.read().splitlines() if line.startswith(prefix)]

    def test_every_gate_runs_the_tests_on_the_chosen_simulator(self):
        choice = {VARIABLE: "name=iPhone 17"}
        code, out = self.own("App/Home.swift", **choice)
        self.assertEqual(code, 0, out)
        self.assertIn(f"tests: destination — iPhone 17 (iOS 26.0, id={udid(8)}), chosen by the environment variable {VARIABLE}", out)
        self.assertIn(f"-destination platform=iOS Simulator,id={udid(8)} ", self.calls()[0])
        # The commit, through own_checks.py.
        sh(self.project.path, "git", "add", "-A")
        os.remove(self.record)
        done = subprocess.run([sys.executable, os.path.join(self.project.path, ".coast-eng-standards/checks/own_checks.py"), "--staged"],
                              cwd=self.project.path, capture_output=True, text=True, env=self.env(**choice))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn(f"id={udid(8)} ", self.calls()[0])
        # The push and the whole battery.
        self.project.commit("a change")
        for args in (("--seat", "tests"), ("--full", "--seat", "tests")):
            os.remove(self.record)
            code, out = self.project.hook("pre-push", *args, env=self.env(**choice))
            self.assertEqual(code, 0, out)
            self.assertIn(f"-destination platform=iOS Simulator,id={udid(8)} ", self.calls()[0], args)
        # With no choice the same gates report the automatic one.
        os.remove(self.record)
        code, out = self.project.hook("pre-push", "--full", "--seat", "tests", env=self.env())
        self.assertEqual(code, 0, out)
        self.assertIn(f"tests: destination — iPhone 17 Pro Max (iOS 26.0, id={udid(7)}), chosen automatically", out)
        self.assertIn(f"id={udid(7)} ", self.calls()[0])
        # The build's destination is no device: it stays the generic simulator.
        os.remove(self.record)
        code, out = self.project.hook("pre-push", "--full", "--seat", "build", env=self.env(**choice))
        self.assertIn("-destination generic/platform=iOS Simulator", "\n".join(self.tool_calls("xcodebuild ")))

    def test_a_clone_s_git_setting_reaches_the_gates_with_no_environment_variable(self):
        sh(self.project.path, "git", "config", "--local", GIT_KEY, f"id={udid(3)}")
        code, out = self.own("App/Home.swift")
        self.assertEqual(code, 0, out)
        self.assertIn(f"chosen by git config {GIT_KEY}", out)
        self.assertIn(f"id={udid(3)} ", self.calls()[0])

    def test_an_invalid_choice_fails_the_tests_and_no_test_runs_anywhere(self):
        code, out = self.own("App/Home.swift", **{VARIABLE: "name=iPhone 99"})
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL tests xcode-destination:0:not-usable: the environment variable "
                      f"{VARIABLE} chooses 'name=iPhone 99': no available simulator is named 'iPhone 99'", out)
        self.assertIn("Simulators this project can use:", out)
        self.assertRegex(out, r"(?m)^gate-time tests \d+ failed$")
        self.assertEqual(self.calls(), [], "no other phone and no Mac")

    def test_after_an_explicit_choice_a_missing_device_is_not_replaced_by_the_mac(self):
        code, out = self.own("App/Home.swift", STUB_NO_DEVICE="1", **{VARIABLE: "name=iPhone 17"})
        self.assertEqual(code, 1, out)
        (build,) = self.tool_calls("xcodebuild build-for-testing ")
        self.assertNotIn("platform=macOS", build)
        self.assertEqual(self.calls(), [], "the build found no device, so no test ran")
        self.assertNotIn("the tests run on the Mac", out)
        # The automatic choice keeps its fallback, and says so.
        code, out = self.own("App/Home.swift", STUB_NO_DEVICE="1")
        self.assertEqual(code, 0, out)
        self.assertIn("tests: no iOS simulator matched, so the tests run on the Mac (Designed for iPad)", out)
        self.assertIn("-destination platform=macOS,variant=Designed for [iPad,iPhone]", self.calls()[0])

    def test_the_finish_time_check_builds_for_one_processor_and_before_its_tests(self):
        # Criterion: one processor for both builds, so neither discards the other's work, and the tests start after both.
        code, out = self.own("App/Home.swift")
        self.assertEqual(code, 0, out)
        actions = [line.split()[1] for line in self.tool_calls("xcodebuild ") if not line.startswith("xcodebuild -list")]
        self.assertEqual(actions, ["build", "build-for-testing", "test-without-building"])
        (build,) = self.tool_calls("xcodebuild build ")
        self.assertTrue(build.endswith(f" ARCHS={os.uname().machine}"), build)
        self.assertEqual(out.count("gate-tests-start\n"), 1, out)
        self.assertLess(out.index("gate-time types"), out.index("gate-tests-start"))
        # The full run still builds for every processor, and tests in one command.
        os.remove(self.record)
        self.project.commit("a change")
        self.project.hook("pre-push", "--full", env=self.env())
        self.assertNotIn("ARCHS=", "\n".join(self.tool_calls("xcodebuild ")))
        self.assertTrue(self.calls()[0].startswith("xcodebuild test "), self.calls())

    def test_the_hook_only_ever_lists_the_simulators(self):
        self.own("App/Home.swift", **{VARIABLE: "name=iPhone 17"})
        self.own("App/Home.swift")
        simctl = {line for line in self.tool_calls("xcrun simctl")}
        self.assertEqual(simctl, {"xcrun simctl list devices available -j"}, "never boot, shutdown, erase or delete")

    def test_two_projects_that_chose_one_simulator_take_turns(self):
        other = XcodeProjectCase("own")
        other.setUp()
        self.addCleanup(other.doCleanups)
        other.project.write("App/Home.swift", "import Foundation\nlet changed = 2\n")
        results = {}

        def check(name, case, record):
            listing = os.path.join(case.project.path, ".git", "own-listing")
            with open(listing, "w", encoding="utf-8") as handle:
                handle.write("App/Home.swift\n")
            env = clean_env(PATH=self.path, STUB_RAN="4", STUB_SIMCTL=self.simulators, STUB_SLEEP="1.5",
                            **{VARIABLE: f"id={udid(8)}"})
            results[name] = case.project.hook("pre-push", "--own", listing, env=env)

        threads = [threading.Thread(target=check, args=(name, case, self.record)) for name, case in (("one", self), ("two", other))]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(120)
        self.assertEqual([results[name][0] for name in ("one", "two")], [0, 0], results)
        # Both projects' xcodebuild wrote to one calls file: no test run started while another was running.
        runs = [line.split()[:2] for line in self.tool_calls("start") + self.tool_calls("end")]
        ordered = sorted(runs, key=lambda each: float(each[1]))
        self.assertEqual([kind for kind, _when in ordered], ["start", "end", "start", "end"], ordered)


if __name__ == "__main__":
    unittest.main()
