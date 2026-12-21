"""Tests for runs.py, the run records (team model B1): a record lands in the local file and on
the records branch through git plumbing alone, a refused push is retried, a failed one is sent
with the next record, and the report counts what it promises.

Run from the repo root:  python3 tools/run_tests.py test_runs
"""

import datetime
import hashlib
import json
import os
import unittest
import unittest.mock

from team_repo import TeamRepo, sh

import runs


def this_month(day=1, hour=0):
    now = datetime.datetime.now(datetime.timezone.utc)
    return f"{now:%Y-%m}-{day:02d}T{hour:02d}:00:00Z"


def snapshot(repo):
    """What a record must not touch: the status, HEAD, the branch checked out and the index."""
    index = os.path.join(repo.path, ".git", "index")
    with open(index, "rb") as handle:
        digest = hashlib.sha256(handle.read()).hexdigest()
    return (repo.git("status", "--porcelain"), repo.head(), repo.git("symbolic-ref", "HEAD"), digest)


class RecordTest(unittest.TestCase):
    def setUp(self):
        self.repo = TeamRepo()
        self.addCleanup(self.repo.cleanup)

    def test_record_appends_locally_and_to_an_orphan_branch_without_touching_tree_index_or_head(self):
        self.repo.write("src/a.ts", "export const a = 2\n")          # a change in the working tree
        self.repo.write("src/b.ts", "export const b = 1\n")
        self.repo.git("add", "src/b.ts")                             # and one in the index
        before = snapshot(self.repo)
        status, out, err = self.repo.run("runs", "record", "--json", json.dumps({"kind": "main-check", "runner": "here"}))
        self.assertEqual(status, 0, out + err)
        self.assertIn("recorded on origin/coast-eng-standards-runs", out)
        self.assertEqual(snapshot(self.repo), before)
        local = self.repo.local_records()
        self.assertEqual(len(local), 1)
        self.assertEqual(local[0]["sha"], self.repo.head())
        self.assertEqual(local[0]["project"], "project")
        self.assertEqual(self.repo.branch_records(), local)
        tip = sh(self.repo.bare, "git", "rev-parse", "coast-eng-standards-runs")
        self.assertEqual(sh(self.repo.bare, "git", "rev-list", "--count", tip), "1", "the first record is an orphan commit")
        self.assertEqual(sh(self.repo.bare, "git", "ls-tree", "--name-only", tip), "runs.jsonl")
        self.repo.run("runs", "record", "--json", json.dumps({"kind": "local", "runner": "here", "note": "second"}))
        self.assertEqual([record["note"] for record in self.repo.branch_records()], ["", "second"])
        self.assertEqual(sh(self.repo.bare, "git", "rev-list", "--count", "coast-eng-standards-runs"), "2")
        self.assertEqual(snapshot(self.repo), before)

    def test_record_without_a_remote_keeps_the_local_file_only(self):
        alone = TeamRepo(remote=False)
        self.addCleanup(alone.cleanup)
        status, out, _ = alone.run("runs", "record", "--json", "{}")
        self.assertEqual(status, 0)
        self.assertIn("no remote", out)
        self.assertEqual(len(alone.local_records()), 1)
        self.assertEqual(alone.git("branch", "--list", "coast-eng-standards-runs"), "")

    def test_no_push_keeps_the_record_local(self):
        status, out, _ = self.repo.run("runs", "record", "--json", "{}", "--no-push")
        self.assertEqual(status, 0)
        self.assertEqual(len(self.repo.local_records()), 1)
        self.assertEqual(self.repo.branch_records(), [])

    def test_a_failed_push_is_one_line_and_the_record_goes_with_the_next_one(self):
        good_url = self.repo.git("remote", "get-url", "origin")
        self.repo.git("remote", "set-url", "origin", good_url + "-missing")
        status, out, _ = self.repo.run("runs", "record", "--json", json.dumps({"note": "first"}))
        self.assertEqual(status, 0)
        self.assertEqual(len(out.strip().splitlines()), 1)
        self.assertIn("kept locally", out)
        self.repo.git("remote", "set-url", "origin", good_url)
        self.repo.run("runs", "record", "--json", json.dumps({"note": "second"}))
        self.assertEqual([record["note"] for record in self.repo.branch_records()], ["first", "second"])

    def test_a_rejected_push_is_fetched_and_retried(self):
        other = os.path.join(os.path.dirname(self.repo.path), "other")
        sh(os.path.dirname(self.repo.path), "git", "clone", "-q", self.repo.bare, other)
        sh(other, "git", "config", "user.name", "T")
        sh(other, "git", "config", "user.email", "t@x")
        runs.record(other, {"note": "from the other clone"})
        real_fetch, calls = runs.fetch_branch, []

        def stale_first(root, remote, branch):   # the first fetch misses the other clone's record
            calls.append(branch)
            return False if len(calls) == 1 else real_fetch(root, remote, branch)

        with unittest.mock.patch.object(runs, "fetch_branch", stale_first), \
                unittest.mock.patch.dict(os.environ, {"PYTHONDONTWRITEBYTECODE": "1"}):
            _, note = runs.record(self.repo.path, {"note": "from here"})
        self.assertGreaterEqual(len(calls), 2, "the refused push fetched again")
        self.assertIn("recorded on origin/coast-eng-standards-runs", note)
        self.assertEqual([record["note"] for record in self.repo.branch_records()], ["from the other clone", "from here"])

    def test_a_kind_outside_the_three_is_refused(self):
        status, _, err = self.repo.run("runs", "record", "--json", json.dumps({"kind": "other"}))
        self.assertEqual(status, 1)
        self.assertIn("kind is one of", err)


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.repo = TeamRepo(remote=False)
        self.addCleanup(self.repo.cleanup)
        rows = [
            {"runner": "self-hosted", "first_try": True, "failed": [], "seconds": {"build": 60, "tests": 1200}, "date": this_month(1)},
            {"runner": "self-hosted", "first_try": False, "failed": ["tests"], "seconds": {"build": 40, "tests": 600}, "date": this_month(2)},
            {"runner": "github-hosted", "first_try": True, "failed": [], "seconds": {"build": 50, "tests": 1800}, "date": this_month(3)},
            {"runner": "self-hosted", "first_try": False, "failed": ["tests", "lint"], "seconds": {"lint": 5, "tests": 300}, "date": this_month(4)},
            {"runner": "self-hosted", "kind": "nightly-deploy", "deployed": True, "date": this_month(5)},   # ran no check
            {"runner": "old", "first_try": True, "failed": [], "seconds": {"build": 3600}, "date": "2001-01-01T00:00:00Z"},
        ]
        for row in rows:
            row.setdefault("kind", "main-check")
            self.repo.run("runs", "record", "--json", json.dumps(row), "--no-push")

    def report(self, *args):
        status, out, err = self.repo.run("runs", "report", "--offline", *args)
        self.assertEqual(status, 0, err)
        return out

    def test_report_counts_the_first_try_rate_the_failures_the_medians_and_the_hours_per_runner(self):
        numbers = json.loads(self.report("--json"))
        self.assertEqual(numbers["runs"], 5, "the deploy-only record ran no check and is not counted")
        self.assertEqual((numbers["first_try"], numbers["rate"]), (3, 60))
        self.assertEqual(numbers["failed"], {"tests": 2, "lint": 1})
        self.assertEqual(numbers["seconds"]["tests"], {"median": 900, "worst": 1800})
        self.assertEqual(numbers["seconds"]["build"], {"median": 55.0, "worst": 3600})
        self.assertEqual(numbers["hours"], {"github-hosted": 0.5, "self-hosted": 0.6})
        text = self.report()
        self.assertIn("First-try passes: 3 of 5 (60%)", text)
        self.assertRegex(text, r"tests\s+2")
        self.assertRegex(text, r"self-hosted\s+0\.6")

    def test_the_report_warns_when_xcode_cloud_is_on_pace_past_its_free_hours(self):
        today = datetime.date(2026, 11, 10)
        rows = [{"kind": "after-merge", "date": "2026-11-0%dT02:00:00Z" % day, "runner": "xcode-cloud",
                 "seconds": {"tests": 3 * 3600}, "first_try": True} for day in (1, 5, 9)]
        numbers = runs.summary(rows, today=today)
        self.assertEqual(numbers["on_pace"]["xcode-cloud"], {"hours": 27.0, "allowance": 25})
        text = runs.report_text(numbers)
        self.assertIn("on pace for 27.0 by the month's end, of 25 free; OVER the free hours at this pace", text)
        under = runs.summary(rows[:1], today=today)
        self.assertNotIn("OVER", runs.report_text(under))

    def test_report_last_counts_only_the_newest_runs(self):
        numbers = json.loads(self.report("--json", "--last", "2"))
        self.assertEqual(numbers["runs"], 2)
        self.assertEqual(numbers["failed"], {"lint": 1, "tests": 1})
        self.assertEqual((numbers["first_try"], numbers["rate"]), (1, 50))

    def test_report_kind_filters(self):
        numbers = json.loads(self.report("--json", "--kind", "local"))
        self.assertEqual(numbers["runs"], 0)

    def test_records_merge_the_branch_and_the_local_file_once_each_newest_first(self):
        found = runs.records(self.repo.path)
        self.assertEqual(len(found), 6)
        self.assertEqual(found[0]["date"], this_month(5))
        self.assertEqual(found[-1]["runner"], "old")


if __name__ == "__main__":
    unittest.main()
