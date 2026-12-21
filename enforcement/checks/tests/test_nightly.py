"""Tests for nightly.py (team model B3): the check after a merge, the fixer loop on a red default
branch, the nightly deploy, the session-start line and the printed schedules.

The battery, the fixer, the notify command and the deploy command are stubs (team_repo.py).

Run from the repo root:  python3 tools/run_tests.py test_nightly
"""

import json
import os
import unittest

from team_repo import TeamRepo

import nightly

CI_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "ci")


class DeployTest(unittest.TestCase):
    def make(self, **config):
        repo = TeamRepo(config=config)
        self.addCleanup(repo.cleanup)
        return repo

    def test_deploy_switched_off_does_nothing(self):
        repo = self.make(deploy={"nightly": False})
        status, out, _ = repo.run("nightly", "deploy")
        self.assertEqual(status, 0)
        self.assertIn("nightly: the nightly deploy is switched off (deploy.nightly)", out)
        self.assertEqual((repo.battery_calls(), repo.lines("deploy")), ([], []))

    def test_green_deploys_and_records_it(self):
        repo = self.make()
        status, out, err = repo.run("nightly", "deploy", "--runner", "night")
        self.assertEqual(status, 0, out + err)
        self.assertEqual(repo.lines("deploy"), ["deployed"])
        record = repo.branch_records()[-1]
        self.assertEqual((record["kind"], record["deployed"], record["runner"], record["sha"]),
                         ("nightly-deploy", True, "night", repo.head()))
        self.assertEqual(repo.lines("notify"), [])

    def test_a_new_project_reports_red_without_an_agent_or_a_deploy(self):
        def use_shipped_default(table, repo):
            table.pop("fixer")
        repo = self.with_config(use_shipped_default)
        repo.set_state("red")
        status, _, _ = repo.run("nightly", "deploy")
        self.assertEqual(status, 1)
        self.assertEqual(repo.lines("fixer"), [])
        self.assertEqual(repo.lines("deploy"), [])
        self.assertIn("after 0 fix attempt", repo.lines("notify")[0])
        self.assertEqual(repo.branch_records()[-1]["failed"], ["tests"])

    def test_red_runs_the_fixer_then_deploys(self):
        repo = self.make()
        red = repo.set_state("red")
        status, out, err = repo.run("nightly", "deploy")
        self.assertEqual(status, 0, out + err)
        (prompt,) = repo.lines("fixer")
        self.assertIn(f"The default branch is red at {red[:8]}. Failed checks: tests.", prompt)
        self.assertIn("tests/a.test.ts", prompt)
        self.assertIn("Never weaken", prompt)
        self.assertIn("Do not deploy.", prompt)
        self.assertEqual(repo.lines("deploy"), ["deployed"])
        records = repo.branch_records()
        self.assertEqual([(r["failed"], r["deployed"], r["fix_attempts"]) for r in records],
                         [(["tests"], False, 0), ([], True, 1)])
        self.assertEqual(records[-1]["sha"], repo.head())
        self.assertNotEqual(repo.head(), red, "the fixer's commit was pulled")

    def test_red_after_every_attempt_does_not_deploy_and_tells_the_builder_in_one_line(self):
        repo = TeamRepo(fixer_args="--noop")   # a fixer that fixes nothing
        self.addCleanup(repo.cleanup)
        repo.set_state("red")
        status, _, _ = repo.run("nightly", "deploy")
        self.assertEqual(status, 1)
        self.assertEqual(len(repo.lines("fixer")), 2)
        self.assertEqual(repo.lines("deploy"), [])
        self.assertEqual(repo.lines("notify"), ["project: not deployed tonight: main is red after 2 fix attempt(s): tests"])
        self.assertEqual([r["fix_attempts"] for r in repo.branch_records()], [0, 1, 2])
        self.assertFalse(any(r["deployed"] for r in repo.branch_records()))

    def test_a_new_commit_after_the_attempts_ran_out_gets_its_own_attempts(self):
        repo = TeamRepo(fixer_args="--noop")
        self.addCleanup(repo.cleanup)
        repo.set_state("red")
        self.assertEqual(repo.run("nightly", "check")[0], 1)
        self.assertEqual(repo.run("nightly", "fix")[0], 1)
        repo.write("another-change", "x\n")
        repo.commit("the builder's next change, still red", push=True)
        self.assertEqual(repo.run("nightly", "check")[0], 1)
        self.assertEqual(repo.branch_records()[-1]["fix_attempts"], 0)
        self.assertEqual(repo.run("nightly", "fix")[0], 1)
        self.assertEqual(len(repo.lines("fixer")), 4, "the new commit got two attempts of its own")

    def test_a_fix_that_never_reached_the_remote_is_not_recorded_green_and_not_deployed(self):
        repo = TeamRepo(fixer_args="--no-push")   # a protected branch refused the fixer's push
        self.addCleanup(repo.cleanup)
        repo.set_state("red")
        status, out, _ = repo.run("nightly", "deploy")
        self.assertEqual(status, 1)
        self.assertIn("the fixer's commit is not on the remote's default branch", out)
        self.assertEqual(repo.lines("deploy"), [])
        self.assertFalse(any(r["deployed"] for r in repo.branch_records()))
        self.assertTrue(all(r["failed"] for r in repo.branch_records()), "nothing was recorded green")

    def with_config(self, change, **kwargs):
        """A repo whose pushed config was changed by `change(table, repo)`: for a deploy command that
        needs the repo's own log paths."""
        repo = TeamRepo(**kwargs)
        self.addCleanup(repo.cleanup)
        path = os.path.join(repo.path, ".coast-eng-standards", "config.json")
        with open(path, encoding="utf-8") as handle:
            table = json.load(handle)
        change(table, repo)
        repo.write(".coast-eng-standards/config.json", json.dumps(table, indent=2))
        repo.commit("the deploy command", push=True)
        return repo

    @staticmethod
    def fails_until_the_fixer_ran(table, repo):
        """The deploy exits 3 until the fixer has been called once."""
        table["deploy"]["command"] = (
            f"if test -s {repo.logs['fixer']}; then echo deployed >> {repo.logs['deploy']}; "
            f"else echo tried >> {repo.logs['deploy']}; echo 'lock timeout'; exit 3; fi")

    @staticmethod
    def always_fails(table, repo):
        """The deploy exits 4 every time."""
        table["deploy"]["command"] = f"echo tried >> {repo.logs['deploy']}; exit 4"

    def test_a_failed_deploy_goes_to_the_agent_and_is_run_again(self):
        repo = self.with_config(self.fails_until_the_fixer_ran, fixer_args="--noop")
        status, out, err = repo.run("nightly", "deploy")
        self.assertEqual(status, 0, out + err)
        (prompt,) = repo.lines("fixer")
        self.assertIn("the deploy command failed", prompt)
        self.assertIn("exited 3.", prompt)
        self.assertIn("lock timeout", prompt)
        self.assertIn("wherever it is", prompt)
        self.assertIn("Do not run the deploy command yourself", prompt)
        self.assertIn("nightly: deploy fix attempt 1 of 2", out)
        self.assertEqual(repo.lines("deploy"), ["tried", "deployed"])
        self.assertEqual([r["deployed"] for r in repo.branch_records()], [False, True])
        self.assertEqual(repo.lines("notify"), [])
        self.assertEqual(len(repo.battery_calls()), 1, "the commit did not change, so it is not checked twice")

    def test_a_deploy_that_keeps_failing_tells_the_builder_after_the_attempts(self):
        repo = self.with_config(self.always_fails, fixer_args="--noop")
        status, _, _ = repo.run("nightly", "deploy")
        self.assertEqual(status, 1)
        self.assertEqual(len(repo.lines("fixer")), 2)
        self.assertEqual(repo.lines("deploy"), ["tried", "tried", "tried"])
        (line,) = repo.lines("notify")
        self.assertTrue(line.startswith("project: not deployed tonight: the deploy command exited 4 after 2 fix attempt(s)"), line)
        self.assertFalse(repo.branch_records()[-1]["deployed"])

    def test_a_failed_deploy_with_no_agent_tells_the_builder_at_once(self):
        def no_agent(table, repo):
            self.always_fails(table, repo)
            table["fixer"]["command"] = ""
        repo = self.with_config(no_agent)
        status, _, _ = repo.run("nightly", "deploy")
        self.assertEqual(status, 1)
        self.assertEqual(repo.lines("deploy"), ["tried"])
        (line,) = repo.lines("notify")
        self.assertIn("the deploy command exited 4 after 0 fix attempt(s)", line)

    def test_nothing_new_since_the_last_deploy_checks_and_deploys_nothing(self):
        repo = self.make()
        repo.run("nightly", "deploy")
        calls = len(repo.battery_calls())
        status, out, _ = repo.run("nightly", "deploy")
        self.assertEqual(status, 0)
        self.assertIn("nightly: nothing new since the last deploy", out)
        self.assertEqual(len(repo.battery_calls()), calls)
        self.assertEqual(repo.lines("deploy"), ["deployed"])

    def test_a_commit_already_checked_green_deploys_without_running_the_battery_again(self):
        repo = self.make()
        repo.run("nightly", "check")
        status, _, _ = repo.run("nightly", "deploy")
        self.assertEqual(status, 0)
        self.assertEqual(len(repo.battery_calls()), 1)
        self.assertEqual(repo.lines("deploy"), ["deployed"])
        self.assertTrue(repo.branch_records()[-1]["deployed"])

    def test_a_checkout_off_the_default_branch_is_not_deployed(self):
        repo = self.make()
        repo.git("checkout", "-q", "-b", "feature")
        status, _, _ = repo.run("nightly", "deploy")
        self.assertEqual(status, 1)
        self.assertEqual(repo.lines("notify"), ["project: not deployed tonight: the checkout is on feature, not main"])


class CheckAndFixTest(unittest.TestCase):
    def setUp(self):
        self.repo = TeamRepo()
        self.addCleanup(self.repo.cleanup)

    def test_check_exits_one_when_red_and_zero_when_green(self):
        self.assertEqual(self.repo.run("nightly", "check", "--runner", "ci")[0], 0)
        self.repo.set_state("red")
        self.assertEqual(self.repo.run("nightly", "check", "--runner", "ci")[0], 1)
        self.assertEqual([r["kind"] for r in self.repo.branch_records()], ["main-check", "main-check"])

    def test_fix_does_nothing_when_green(self):
        self.repo.run("nightly", "check")
        status, out, _ = self.repo.run("nightly", "fix")
        self.assertEqual(status, 0)
        self.assertIn("nothing to fix", out)
        self.assertEqual(self.repo.lines("fixer"), [])

    def test_fix_hands_a_red_main_to_the_fixer_and_records_the_attempt(self):
        self.repo.set_state("red")
        self.repo.run("nightly", "check")
        status, out, err = self.repo.run("nightly", "fix")
        self.assertEqual(status, 0, out + err)
        self.assertEqual(len(self.repo.lines("fixer")), 1)
        last = self.repo.branch_records()[-1]
        self.assertEqual((last["failed"], last["fix_attempts"], last["kind"]), ([], 1, "main-check"))
        self.assertEqual(self.repo.lines("notify"), [])

    def test_red_prints_one_line_when_red_and_nothing_when_green(self):
        self.repo.run("nightly", "check")
        self.assertEqual(self.repo.run("nightly", "red")[1], "")
        self.repo.set_state("red")
        self.repo.run("nightly", "check")
        out = self.repo.run("nightly", "red")[1]
        self.assertEqual(len(out.strip().splitlines()), 1)
        self.assertIn("The default branch is RED on record", out)
        self.assertIn("tests/a.test.ts", out)


class ScheduleTest(unittest.TestCase):
    def test_each_printed_schedule_carries_the_deploy_time(self):
        repo = TeamRepo(config={"deploy": {"time": "04:05"}}, remote=False)
        self.addCleanup(repo.cleanup)
        out = {form: repo.run("nightly", "schedule", "--print", form)[1] for form in ("launchd", "cron", "systemd")}
        self.assertIn("<key>Hour</key>\n    <integer>4</integer>", out["launchd"])
        self.assertIn("<key>Minute</key>\n    <integer>5</integer>", out["launchd"])
        self.assertIn(os.path.join(repo.path, ".coast-eng-standards", "checks", "nightly.py"), out["launchd"])
        cron_line = [line for line in out["cron"].splitlines() if not line.startswith("#")][0]
        self.assertTrue(cron_line.startswith("5 4 * * * "), cron_line)
        self.assertIn("nightly.py deploy", cron_line)
        self.assertIn("OnCalendar=*-*-* 04:05:00", out["systemd"])
        self.assertIn("[Timer]", out["systemd"])
        self.assertIn(f"WorkingDirectory={repo.path}", out["systemd"])

    def test_the_example_plist_is_what_schedule_prints_with_placeholders(self):
        with open(os.path.join(CI_DIR, "nightly.launchd.plist.example"), encoding="utf-8") as handle:
            self.assertEqual(handle.read(), nightly.launchd(nightly.PLACEHOLDERS, raw=True))


class TemplatesTest(unittest.TestCase):
    def read(self, name):
        with open(os.path.join(CI_DIR, name), encoding="utf-8") as handle:
            return handle.read()

    def test_the_optional_runner_only_checks_on_the_owners_machine(self):
        text = self.read("main-check.yml")
        runners = [line.strip() for line in text.splitlines() if line.strip().startswith("runs-on:")]
        self.assertEqual(runners, ["runs-on: [self-hosted, coast-eng-standards]"])
        self.assertIn("nightly.py check --runner self-hosted", text)
        self.assertNotIn("schedule:", text)
        self.assertNotIn("nightly.py fix", text)

    def test_the_xcode_cloud_script_runs_the_seats_that_need_no_build(self):
        text = self.read("ci_post_clone.sh")
        self.assertTrue(text.startswith("#!/bin/sh\n"))
        self.assertIn("set -e", text)
        self.assertIn('cd "$CI_PRIMARY_REPOSITORY_PATH"', text)
        self.assertIn("--seat lint,format,rules-scan,jscpd", text)
        self.assertTrue(os.access(os.path.join(CI_DIR, "ci_post_clone.sh"), os.X_OK))


if __name__ == "__main__":
    unittest.main()
