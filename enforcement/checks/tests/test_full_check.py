"""Tests for full_check.py (team model B2): the whole battery runs once per set of commits, a
re-run takes only what failed and what changed since, and ``may-run`` lets a whole test run or
type check through once and refuses it after, unless the builder excused the rule.

The battery is a stub (team_repo.py) put in place of the pre-push hook through
COAST_STANDARDS_FULL_COMMAND; no real test runner or type checker runs.

Run from the repo root:  python3 tools/run_tests.py test_full_check
"""

import datetime
import json
import unittest

from team_repo import TeamRepo

import full_check


class RunTest(unittest.TestCase):
    def setUp(self):
        self.repo = TeamRepo()
        self.addCleanup(self.repo.cleanup)

    def run_check(self, *args, **env):
        return self.repo.run("full_check", "run", "--kind", "main-check", "--runner", "test", *args, **env)

    def test_a_fresh_commit_runs_the_whole_battery_and_records_it(self):
        status, out, err = self.run_check()
        self.assertEqual(status, 0, out + err)
        self.assertEqual(self.repo.battery_calls(), [{"args": ["--full"], "retry": None}])
        self.assertIn("gate-time build 3 ok", out, "the battery's output is echoed")
        (record,) = self.repo.branch_records()
        self.assertEqual((record["sha"], record["kind"], record["runner"]), (self.repo.head(), "main-check", "test"))
        self.assertTrue(record["first_try"])
        self.assertEqual(record["failed"], [])
        self.assertEqual(record["seconds"], {"build": 3, "tests": 5}, "a skipped seat has no time")
        self.assertIsNone(record["since"])

    def test_legacy_green_history_is_kept_but_cannot_skip_verification(self):
        full_check.runs.record(self.repo.path, {"kind": "main-check", "sha": self.repo.head(),
                                               "seconds": {"tests": 3}, "failed": []})
        self.assertEqual(self.run_check(STUB_STATE="red")[0], 1)
        self.assertEqual([call["args"] for call in self.repo.battery_calls()], [["--full"]])
        self.assertEqual([row["failed"] for row in self.repo.branch_records()], [[], ["tests"]])

    def test_the_same_commit_again_passes_without_running_or_recording(self):
        self.run_check()
        status, out, _ = self.run_check()
        self.assertEqual(status, 0)
        self.assertIn(f"full-check: {self.repo.head()[:8]} already passed", out)
        self.assertEqual(len(self.repo.battery_calls()), 1)
        self.assertEqual(len(self.repo.local_records()), 1)

    def test_a_failed_commit_runs_again_only_since_itself_with_the_failed_tests_and_is_not_first_try(self):
        head = self.repo.set_state("red")
        status, out, _ = self.run_check()
        self.assertEqual(status, 1)
        self.assertIn("full-check: RED. tests", out)
        self.assertIn(" FAIL  tests/a.test.ts > adds two numbers", out.split("full-check: RED.")[1])
        first = self.repo.local_records()[-1]
        self.assertEqual((first["failed"], first["failed_tests"], first["first_try"]), (["tests"], ["tests/a.test.ts"], False))
        status, out, _ = self.run_check(STUB_STATE="green")
        self.assertEqual(status, 0, out)
        call = self.repo.battery_calls()[-1]
        self.assertEqual(call["args"][:3], ["--full", "--since", head])
        self.assertEqual(call["args"][3], "--retry-tests")
        self.assertEqual(call["retry"], ["tests/a.test.ts"])
        second = self.repo.local_records()[-1]
        self.assertEqual((second["failed"], second["first_try"], second["since"]), ([], False, head))

    def test_a_descendant_commit_runs_since_its_ancestor(self):
        ancestor = self.repo.head()
        self.run_check()
        self.repo.write("src/a.ts", "export const a = 3\n")
        self.repo.commit("change a")
        status, _, _ = self.run_check()
        self.assertEqual(status, 0)
        self.assertEqual(self.repo.battery_calls()[-1], {"args": ["--full", "--since", ancestor], "retry": None})
        self.assertTrue(self.repo.local_records()[-1]["first_try"])

    def test_a_red_seat_runs_again_whole_and_the_passed_seats_only_on_what_changed(self):
        import full_check
        base = {"sha": "a" * 40, "failed": ["lint"], "failed_tests": []}
        head = "b" * 40
        self.assertEqual(full_check.battery_calls(self.repo.path, base, base["sha"]), [["--full", "--seat", "lint"]],
                         "the same commit: only the failed seat, on the whole tree")
        calls = full_check.battery_calls(self.repo.path, base, head)
        self.assertEqual(calls[0], ["--full", "--seat", "lint"])
        self.assertEqual(calls[1][:3], ["--full", "--since", base["sha"]])
        self.assertNotIn("lint", calls[1][-1].split(","))
        self.assertIn("tests", calls[1][-1].split(","))
        no_files = dict(base, failed=["tests"])
        self.assertEqual(full_check.battery_calls(self.repo.path, no_files, base["sha"]), [["--full", "--seat", "tests"]],
                         "failed tests with no file list run whole: nothing else names them")
        self.assertEqual(full_check.battery_calls(self.repo.path, dict(base, failed=["battery"]), head), [["--full"]])

    def test_a_record_on_the_branch_alone_counts_after_a_fetch(self):
        self.run_check()
        clone = TeamRepo(remote=False)
        self.addCleanup(clone.cleanup)
        clone.git("remote", "add", "origin", self.repo.bare)
        clone.git("fetch", "-q", "origin")
        clone.git("reset", "-q", "--hard", "origin/main")
        status, out, _ = clone.run("full_check", "run")
        self.assertEqual(status, 0)
        self.assertIn("already passed", out)
        self.assertEqual(clone.battery_calls(), [])

    def test_changed_tracked_files_refuse_the_run(self):
        self.repo.write("src/a.ts", "export const a = 9\n")
        status, _, err = self.run_check()
        self.assertEqual(status, 1)
        self.assertIn("FAIL full-check HEAD:0:dirty", err)
        self.assertEqual(self.repo.battery_calls(), [])

    def test_no_record_keeps_the_record_out(self):
        status, _, _ = self.run_check("--no-record")
        self.assertEqual(status, 0)
        self.assertEqual(self.repo.local_records(), [])

    def test_status_names_the_newest_record_in_two_lines(self):
        self.run_check()
        _, out, _ = self.repo.run("full_check", "status")
        lines = out.strip().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertIn(f"{self.repo.head()[:8]} passed", lines[0])
        self.assertIn("this commit", lines[0])


class ParseTest(unittest.TestCase):
    def test_gate_time_and_failed_test_lines_become_the_record(self):
        seconds, failed, tests = full_check.parse_battery([
            "gate-time build 12.5 ok", "gate-time tests 30 failed", "gate-time lint 0 skipped",
            "gate-failed-test tests/a b.test.ts", "gate-failed-test tests/a b.test.ts", "noise"])
        self.assertEqual(seconds, {"build": 12.5, "tests": 30})
        self.assertEqual(failed, ["tests"])
        self.assertEqual(tests, ["tests/a b.test.ts"])


class MayRunTest(unittest.TestCase):
    def setUp(self):
        self.repo = TeamRepo()
        self.addCleanup(self.repo.cleanup)

    def may_run(self, kind="tests"):
        return self.repo.run("full_check", "may-run", kind)

    def test_a_whole_run_is_allowed_once_then_refused(self):
        status, _, _ = self.may_run()
        self.assertEqual(status, 0)
        status, _, err = self.may_run()
        self.assertEqual(status, 2)
        self.assertIn("full-run-once: a whole test run is already on record", err)
        self.assertEqual(self.may_run("types")[0], 0, "the mark is per kind")

    def test_a_record_on_an_ancestor_refuses_and_names_what_to_run_instead(self):
        ancestor = self.repo.head()
        self.repo.run("full_check", "run")
        self.repo.write("src/a.ts", "export const a = 4\n")
        self.repo.commit("change a")
        status, _, err = self.may_run()
        self.assertEqual(status, 2)
        self.assertIn(ancestor[:8], err)
        self.assertIn("Instead, run only:", err)
        self.assertIn("src/a.ts", err)
        status, _, err = self.may_run("types")
        self.assertEqual(status, 2)
        self.assertIn("end your turn. The finish-time check (own-checks-at-stop) type-checks", err)

    def test_after_merge_with_a_records_branch_refuses(self):
        repo = TeamRepo(config={"full_checks": {"where": "after-merge"}})
        self.addCleanup(repo.cleanup)
        self.assertEqual(repo.run("full_check", "may-run", "tests")[0], 0, "no records branch yet")
        repo.run("runs", "record", "--json", json.dumps({"note": "a run elsewhere", "sha": "0" * 40}))
        repo.write("src/a.ts", "export const a = 5\n")
        repo.commit("change a")
        status, _, err = repo.run("full_check", "may-run", "types")
        self.assertEqual(status, 2)
        self.assertIn("after-merge", err)

    def test_an_unexpired_excuse_lets_it_through_and_an_expired_one_does_not(self):
        self.may_run()
        tomorrow = (datetime.date.today() + datetime.timedelta(days=1)).isoformat()
        excuse = {"seat": "full-run-once", "reason": "the runner is down", "who": "the builder", "when": "2026-01-01", "until": tomorrow}
        self.repo.write(".coast-eng-standards/rules-exceptions.json", json.dumps({"exceptions": [excuse]}))
        status, out, _ = self.may_run()
        self.assertEqual(status, 0)
        self.assertIn("excused by the builder until", out)
        excuse["until"] = "2001-01-01"
        self.repo.write(".coast-eng-standards/rules-exceptions.json", json.dumps({"exceptions": [excuse]}))
        status, _, err = self.may_run()
        self.assertEqual(status, 2)
        self.assertIn("expired 2001-01-01", err)


if __name__ == "__main__":
    unittest.main()
