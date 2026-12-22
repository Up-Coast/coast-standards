"""Compare real Git objects, including an attempted rewrite of the expected result."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

GUARD = Path(__file__).resolve().parents[1] / "contract_guard.py"


class ContractGuard(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.git("init", "-q", "-b", "main")
        self.test = self.root / "contracts" / "visitor.test.ts"
        self.test.parent.mkdir()
        self.test.write_text("expect(response.status).toBe(403);\n")
        self.base = self.commit()

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, text=True).strip()

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "fixture")
        return self.git("rev-parse", "HEAD")

    def check(self, candidate, *paths, verify=None):
        mode = ["--verify", *verify] if verify is not None else ["--evidence-only"]
        return subprocess.run([sys.executable, GUARD, self.base, candidate, *paths, *mode],
                              cwd=self.root, capture_output=True, text=True)

    def test_implementation_can_change_but_a_rewritten_expectation_cannot_hide_in_the_diff(self):
        (self.root / "policy.ts").write_text("export const status = 200;\n")
        implementation = self.commit()
        self.test.write_text("expect(response.status).toBe(200);\n")
        rewritten = self.commit()
        self.test.rename(self.root / "moved.ts")
        moved = self.commit()
        result = self.check(implementation, "contracts")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["candidate"], implementation)
        for commit in (rewritten, moved):
            result = self.check(commit, "contracts")
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertEqual(json.loads(result.stdout)["changed"], ["contracts/visitor.test.ts"])

    def test_no_verdict_for_a_missing_baseline_path_or_moving_ref(self):
        for candidate, path in ((self.base, "missing"), ("HEAD", "contracts"), (self.base, "contracts/*")):
            self.assertEqual(self.check(candidate, path).returncode, 2)

    def test_scoped_review_blocks_unrelated_edits_before_running_the_verifier(self):
        old = self.root / "outside.ts"
        old.write_text("unchanged\n")
        self.base = self.commit()
        feature = self.root / "src" / "import"
        feature.mkdir(parents=True)
        (feature / "retry.ts").write_text("retry()\n")
        (self.root / "notes.md").write_text("Recovery behaviour\n")
        allowed = self.commit()
        scope = ("contracts", "--allow-change", "src/import", "--allow-change", "notes.md")
        runner = [sys.executable, "-I", "-c", "pass"]
        ok = self.check(allowed, *scope, verify=runner)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(json.loads(ok.stdout)["verification"], "passed")
        old.rename(feature / "moved.ts")
        (feature / "redirect.ts").symlink_to(self.test)
        (feature.parent / "import-old.ts").write_text("unrelated()\n")
        result = self.check(self.commit(), *scope, verify=runner)
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["out_of_scope"], ["outside.ts", "src/import-old.ts", "src/import/redirect.ts"])
        self.assertEqual(report["verification"], "not-run")

    def test_scoped_review_never_overrides_protected_evidence(self):
        self.test.write_text("expect(response.status).toBe(200);\n")
        changed = self.commit()
        result = self.check(changed, "contracts/visitor.test.ts", "--allow-change", "contracts")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)["changed"], ["contracts/visitor.test.ts"])
        for path in ("", ".", "../src", "/src", "src//other"):
            self.assertEqual(self.check(changed, "contracts", "--allow-change", path).returncode, 2)

    def test_verification_requires_the_exact_clean_revision_and_a_successful_runner(self):
        paths = ["contracts/visitor.test.ts"]
        runner = [sys.executable, "-I", "-c", "import sys; sys.exit(int(sys.argv[1]))"]
        wrong = self.check(self.base, *paths, verify=runner + ["1"])
        self.assertEqual(wrong.returncode, 1, wrong.stderr)
        self.assertEqual(json.loads(wrong.stdout)["verification"], "failed")
        right = self.check(self.base, *paths, verify=runner + ["0"])
        self.assertEqual(right.returncode, 0, right.stderr)
        self.assertEqual(json.loads(right.stdout)["verification"], "passed")
        self.test.write_text("changed")
        self.assertEqual(self.check(self.base, *paths, verify=runner + ["0"]).returncode, 2)
        changed = self.commit()
        self.assertEqual(self.check(self.base, *paths, verify=runner + ["0"]).returncode, 2)
        result = self.check(changed, *paths, verify=runner + ["0"])
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)["verification"], "not-run")
