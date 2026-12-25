"""Tests for own_checks.py: the finish-time check and the push seat that trusts it.

Every run goes through a real subprocess in a throwaway git repository. The checks themselves
(``pre-push --own``) are replaced by a stub through ``COAST_STANDARDS_OWN_COMMAND``: it records each call
with the files it was handed, prints the hook's ``gate-time`` lines, and fails while a marker file
exists. The machine lock lives in the test's own temp folder (TMPDIR), so no other run on the
machine is touched. The hook's own ``--own`` mode is tested in test_hooks_and_adopt.py.

Run from the repo root:  python3 -m unittest discover -s enforcement/checks/tests
"""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest

CHECKS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OWN_CHECKS = os.path.join(CHECKS_DIR, "own_checks.py")
sys.path.insert(0, CHECKS_DIR)
sys.dont_write_bytecode = True

from own_checks import STOP_SECONDS  # noqa: E402

GIT_REDIRECT_VARIABLES = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY",
                          "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_PREFIX", "GIT_NAMESPACE", "COAST_STANDARDS_PLATFORM",
                          "COAST_STANDARDS_OWN_COMMAND")

STUB = """#!/bin/sh
# A stand-in for `sh pre-push --own <listing>`.
printf 'start %s %s\\n' "$(date +%s)" "$(tr '\\n' ' ' < "$2")" >> "$STUB_CALLS"
echo $$ > "$STUB_CALLS.pid"
if [ -n "${STUB_BUILD_SLEEP:-}" ]; then sleep "$STUB_BUILD_SLEEP"; fi
echo "gate-tests-start"
if [ -n "${STUB_SLEEP:-}" ]; then sleep "$STUB_SLEEP"; fi
printf 'end %s\\n' "$(date +%s)" >> "$STUB_CALLS"
if [ -n "${STUB_STATUS:-}" ]; then exit "$STUB_STATUS"; fi
echo "gate-time format 0 ok"
if [ -n "${STUB_PARTIAL:-}" ]; then
  echo "gate-time lint 0 ok"
  exit 0
fi
if [ -n "${STUB_UNJUDGED:-}" ]; then
  echo "gate-time lint 0 ok"
  echo "gate-time types 3 ok"
  echo "gate-unjudged tests $STUB_UNJUDGED"
  echo "gate-time tests 0 skipped"
  exit 0
fi
if [ -n "${STUB_LEGIT_SKIP:-}" ]; then
  echo "gate-time lint 0 ok"
  echo "gate-time types 3 ok"
  echo "gate: tests SKIPPED — no test target depends on what changed (Other)"
  echo "gate-time tests 0 skipped"
  exit 0
fi
if [ -n "${STUB_NO_TESTS:-}" ]; then
  echo "gate-no-tests vitest selected no tests."
  echo "gate-time tests 1 skipped"
  exit 0
fi
if [ -f "$STUB_FAIL" ]; then
  echo "gate: lint (1 changed file(s))"
  echo "FAIL lint src/a.ts:1:no-unused-vars: 'x' is never used"
  echo "gate: lint (1 changed file(s)) failed" >&2
  echo "gate-time lint 2 failed"
  echo "gate-time types 3 ok"
  echo "gate-time tests 1 ok"
  exit 1
fi
echo "gate-time lint 0 ok"
echo "gate-time types 3 ok"
echo "gate-time tests 1 ok"
exit 0
"""


def git(cwd, *args):
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env=base_env())
    if done.returncode != 0:
        raise RuntimeError(f"git {args} failed:\n{done.stderr}")
    return done.stdout.strip()


def base_env():
    env = {key: value for key, value in os.environ.items() if key not in GIT_REDIRECT_VARIABLES}
    env.update(GIT_AUTHOR_NAME="T", GIT_AUTHOR_EMAIL="t@x", GIT_COMMITTER_NAME="T", GIT_COMMITTER_EMAIL="t@x")
    return env


class Project:
    """A throwaway web-shaped repository with a stub battery and a temp folder of its own."""

    def __init__(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.realpath(os.path.join(self.dir.name, "work"))
        self.tmp = os.path.join(self.dir.name, "tmp")
        os.makedirs(self.path)
        os.makedirs(self.tmp)
        git(self.path, "init", "-q", "-b", "main")
        self.write(".coast-eng-standards/platform", "web\n")
        self.write("src/a.ts", "export const a = 1;\n")
        self.write("src/b.ts", "export const b = 2;\n")
        self.write("docs/notes.md", "notes\n")
        git(self.path, "add", "-A")
        git(self.path, "commit", "-q", "-m", "start")
        self.stub = os.path.join(self.dir.name, "stub-battery")
        with open(self.stub, "w", encoding="utf-8") as handle:
            handle.write(STUB)
        os.chmod(self.stub, 0o755)
        self.calls = os.path.join(self.dir.name, "calls.txt")
        self.fail_marker = os.path.join(self.dir.name, "fail")
        self.git_dir = os.path.join(self.path, ".git")

    def write(self, relative, content):
        full = os.path.join(self.path, relative)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as handle:
            handle.write(content)
        return full

    def env(self, **extra):
        env = base_env()
        env.update(COAST_STANDARDS_OWN_COMMAND=self.stub, STUB_CALLS=self.calls, STUB_FAIL=self.fail_marker, TMPDIR=self.tmp)
        env.update(extra)
        return env

    def failing(self, on=True):
        if on:
            open(self.fail_marker, "w").close()
        elif os.path.exists(self.fail_marker):
            os.remove(self.fail_marker)

    def own(self, *args, event=None, **extra):
        return subprocess.run([sys.executable, OWN_CHECKS, *args], cwd=self.path, capture_output=True, text=True,
                              input=json.dumps(event) if event is not None else "", env=self.env(**extra))

    def event(self, name, session="s1", agent=None, **fields):
        event = {"session_id": session, "transcript_path": "/dev/null", "cwd": self.path, "hook_event_name": name}
        if agent:
            event.update(agent_id=agent, agent_type="general-purpose")
        event.update(fields)
        return event

    def touch(self, relative, session="s1", agent=None):
        event = self.event("PostToolUse", session, agent, tool_name="Edit",
                           tool_input={"file_path": os.path.join(self.path, relative)})
        return self.own("--touched", event=event)

    def stop(self, session="s1", agent=None, active=False, **extra):
        name = "SubagentStop" if agent else "Stop"
        return self.own("--stop", event=self.event(name, session, agent, stop_hook_active=active,
                                                    last_assistant_message="done"), **extra)

    def call_count(self):
        if not os.path.exists(self.calls):
            return 0
        with open(self.calls, encoding="utf-8") as handle:
            return sum(1 for line in handle if line.startswith("start "))

    def last_files(self):
        with open(self.calls, encoding="utf-8") as handle:
            starts = [line.split()[2:] for line in handle if line.startswith("start ")]
        return starts[-1]

    def log(self):
        with open(os.path.join(self.git_dir, "coast-eng-standards-gate", "own-checks.jsonl"), encoding="utf-8") as handle:
            return [json.loads(line) for line in handle if line.strip()]

    def cleanup(self):
        self.dir.cleanup()


class OwnChecksCase(unittest.TestCase):
    def setUp(self):
        self.project = Project()
        self.addCleanup(self.project.cleanup)


class Touched(OwnChecksCase):
    def test_touched_files_are_recorded_per_session_and_per_agent(self):
        p = self.project
        self.assertEqual(p.touch("src/a.ts").returncode, 0)
        p.touch("src/a.ts")   # once only
        p.touch("src/b.ts", agent="agent-7")
        p.touch("src/b.ts", session="s2")
        own = os.path.join(p.git_dir, "coast-eng-standards-gate", "own")
        with open(os.path.join(own, "s1.touched"), encoding="utf-8") as handle:
            self.assertEqual(handle.read().splitlines(), ["src/a.ts"])
        with open(os.path.join(own, "s1.agent-7.touched"), encoding="utf-8") as handle:
            self.assertEqual(handle.read().splitlines(), ["src/b.ts"])
        with open(os.path.join(own, "s2.touched"), encoding="utf-8") as handle:
            self.assertEqual(handle.read().splitlines(), ["src/b.ts"])

    def test_a_path_outside_the_repository_is_not_recorded(self):
        p = self.project
        outside = os.path.join(p.dir.name, "elsewhere.ts")
        event = p.event("PostToolUse", tool_name="Write", tool_input={"file_path": outside})
        self.assertEqual(p.own("--touched", event=event).returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(p.git_dir, "coast-eng-standards-gate", "own", "s1.touched")))


    def test_a_file_in_a_nested_worktree_is_recorded_and_checked_there(self):
        # criterion: an agent's edit in a worktree nested in the project is recorded in that
        # worktree and checked there at stop, never skipped and never linted from the main folder.
        p = self.project
        nested = os.path.join(p.path, ".claude", "worktrees", "agent")
        git(p.path, "worktree", "add", "-q", nested, "-b", "agent")
        event = p.event("PostToolUse", tool_name="Write",
                        tool_input={"file_path": os.path.join(nested, "src", "a.ts")})
        self.assertEqual(p.own("--touched", event=event).returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(p.git_dir, "coast-eng-standards-gate", "own", "s1.touched")))
        own_dir = git(nested, "rev-parse", "--absolute-git-dir").strip()
        with open(os.path.join(own_dir, "coast-eng-standards-gate", "own", "s1.touched"), encoding="utf-8") as handle:
            self.assertEqual(handle.read().splitlines(), ["src/a.ts"])
        with open(os.path.join(nested, "src", "a.ts"), "a", encoding="utf-8") as handle:
            handle.write("export const c = 3;\n")
        self.project.stop()
        self.assertEqual(self.project.call_count(), 1)


class Stop(OwnChecksCase):
    def test_nothing_touched_passes_without_running(self):
        result = self.project.stop()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.project.call_count(), 0)

    def test_documents_alone_pass_without_running(self):
        self.project.touch("docs/notes.md")
        result = self.project.stop()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.project.call_count(), 0)

    def test_a_failing_piece_refuses_with_its_lines_and_an_unchanged_retry_is_not_run_again(self):
        p = self.project
        p.touch("src/a.ts")
        p.touch("docs/notes.md")
        p.failing()
        result = p.stop()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("own-checks-at-stop: lint failed (2 s)", result.stderr)
        self.assertIn("FAIL lint src/a.ts:1:no-unused-vars", result.stderr)
        self.assertTrue(result.stderr.rstrip().endswith(
            "own-checks-at-stop: fix these, or say plainly which you could not fix and why, then finish."))
        self.assertLessEqual(len(result.stderr.strip().splitlines()), 60)
        self.assertEqual(p.last_files(), ["src/a.ts"], "only code is handed to the checks")
        # The same content again: refused with the stored lines, the checks not run a second time.
        again = p.stop()
        self.assertEqual(again.returncode, 2)
        self.assertIn("not run again", again.stderr)
        self.assertIn("FAIL lint src/a.ts:1:no-unused-vars", again.stderr)
        self.assertEqual(p.call_count(), 1)
        self.assertEqual([entry["result"] for entry in p.log()], ["fail", "cached-fail"])
        self.assertEqual(p.log()[0]["failed"], ["lint"])
        self.assertEqual(p.log()[0]["seconds"], {"format": 0, "lint": 2, "types": 3, "tests": 1})

    def test_a_fix_passes_and_is_then_cached(self):
        p = self.project
        p.touch("src/a.ts")
        p.failing()
        self.assertEqual(p.stop().returncode, 2)
        folder = Path(p.git_dir, "coast-eng-standards-gate", "own")
        refusal = folder / "s1.log"
        self.assertIn("FAIL lint", refusal.read_text())
        self.assertFalse(list(folder.glob("*.listing")))
        p.write("src/a.ts", "export const a = 11;\n")
        p.failing(False)
        result = p.stop()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(p.call_count(), 2)
        self.assertEqual(p.stop().returncode, 0)
        self.assertEqual(p.call_count(), 2, "an unchanged pass is not run again")
        self.assertEqual([entry["result"] for entry in p.log()], ["fail", "pass", "cached-pass"])
        self.assertIn("FAIL lint", refusal.read_text(), "a successful retry preserves the last failure")

    def test_equal_bytes_at_another_path_cannot_borrow_a_pass(self):
        p = self.project
        p.write("src/b.ts", "export const a = 1;\n")
        p.touch("src/a.ts")
        self.assertEqual(p.stop().returncode, 0)
        git(p.path, "add", "src/b.ts")
        p.failing()
        self.assertEqual(p.own("--staged").returncode, 1)
        self.assertEqual(p.last_files(), ["src/b.ts"])

    def test_excluded_tests_are_reported_without_caching_a_pass(self):
        p = self.project
        p.write("src/a.ts", "export const a = 3;\n")
        result = p.own("--worktree", STUB_NO_TESTS="1")
        self.assertEqual(result.returncode, 2)
        self.assertIn("no selected tests ran", result.stderr)
        self.assertEqual(p.log()[-1]["result"], "not-judged")
        self.assertEqual(p.own("--worktree").returncode, 0)
        self.assertEqual(p.call_count(), 2)

    def test_worktree_checks_code_once_across_editors_and_git_until_inputs_change(self):
        p = self.project
        p.write("src/a.ts", "export const a = 3;\n")
        git(p.path, "add", "src/a.ts")
        p.write("src/b.ts", "export const b = 4;\n")
        p.write("src/new.ts", "export const c = 5;\n")
        self.assertEqual(p.own("--worktree").returncode, 0)
        folder = Path(p.git_dir, "coast-eng-standards-gate", "own")
        self.assertFalse(list(folder.glob("*.log")), "a pass needs only its summary and cache")
        self.assertFalse(list(folder.glob("*.listing")))
        self.assertEqual(sorted(p.last_files()), ["src/a.ts", "src/b.ts", "src/new.ts"])
        self.assertEqual(git(p.path, "diff", "--cached", "--name-only"), "src/a.ts")
        self.assertEqual(p.own("--staged").returncode, 0)
        self.assertEqual(p.call_count(), 1)
        p.write("package.json", "{}\n")
        p.failing()
        self.assertEqual(p.own("--staged").returncode, 1)
        self.assertEqual(p.own("--worktree").returncode, 1)
        self.assertEqual(p.call_count(), 3)

    def test_a_stored_failure_runs_again_once_anything_else_in_the_tree_changed(self):
        p = self.project
        p.touch("src/a.ts")
        p.failing()
        self.assertEqual(p.stop().returncode, 2)
        p.write("package.json", "{}\n")   # the fix was a config file or an install, not the touched file
        p.failing(False)
        result = p.stop()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(p.call_count(), 2)

    def test_stop_hook_active_still_refuses(self):
        p = self.project
        p.touch("src/a.ts")
        p.failing()
        self.assertEqual(p.stop(active=True).returncode, 2)

    def test_a_deleted_file_is_not_checked(self):
        p = self.project
        p.touch("src/b.ts")
        os.remove(os.path.join(p.path, "src/b.ts"))
        self.assertEqual(p.stop().returncode, 0)
        self.assertEqual(p.call_count(), 0)

    def test_a_subagent_is_held_to_its_own_files_and_the_session_to_all(self):
        p = self.project
        p.touch("src/a.ts")
        p.touch("src/b.ts", agent="agent-7")
        self.assertEqual(p.stop(agent="agent-7").returncode, 0)
        self.assertEqual(p.last_files(), ["src/b.ts"])
        self.assertEqual(p.stop().returncode, 0)
        self.assertEqual(p.last_files(), ["src/a.ts"], "the subagent's check already passed src/b.ts as it is")
        self.assertEqual(p.call_count(), 2)

    def test_past_the_time_limit_the_run_is_killed_and_not_judged(self):
        p = self.project
        p.write(".coast-eng-standards/config.json", json.dumps({"own_checks": {"seconds": 2}}))
        p.touch("src/a.ts")
        started = time.time()
        result = p.stop(STUB_SLEEP="60")
        self.assertLess(time.time() - started, 20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("own-checks-at-stop: NOT JUDGED — the tests did not finish in 2 s", result.stdout)
        folder = Path(p.git_dir, "coast-eng-standards-gate", "own")
        self.assertTrue((folder / "s1.log").is_file())
        self.assertFalse(list(folder.glob("*.listing")))
        with open(p.calls + ".pid", encoding="utf-8") as handle:
            pid = int(handle.read())
        time.sleep(0.5)
        with self.assertRaises(ProcessLookupError, msg="the stub's process is gone"):
            os.kill(pid, 0)
        self.assertEqual(p.log()[-1]["result"], "not-judged")


    def test_time_before_the_tests_start_is_not_counted(self):
        # Criterion: the limit is on the tests. A build that takes longer than it is never stopped by it.
        p = self.project
        p.write(".coast-eng-standards/config.json", json.dumps({"own_checks": {"seconds": 2}}))
        p.write("src/a.ts", "export const a = 9;\n")
        git(p.path, "add", "-A")
        result = p.own("--staged", STUB_BUILD_SLEEP="4")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(p.log()[-1]["result"], "pass")

    def test_the_end_of_a_turn_stops_before_claude_code_would_stop_it(self):
        # Criterion: a long build at a turn's end is recorded as not judged and its process ends.
        p = self.project
        p.touch("src/a.ts")
        code = (f"import sys; sys.dont_write_bytecode = True; sys.path.insert(0, {CHECKS_DIR!r}); import own_checks; "
                "own_checks.STOP_SECONDS = 2; sys.exit(own_checks.main(['--stop']))")
        done = subprocess.run([sys.executable, "-c", code], cwd=p.path, capture_output=True, text=True,
                              env=p.env(STUB_BUILD_SLEEP="60"), input=json.dumps(p.event("Stop")), timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("NOT JUDGED — the checks did not finish in 2 s, the longest a turn's end may take", done.stdout)
        self.assertEqual(p.log()[-1]["why"], "turn-limit")

    def test_the_turn_s_own_limit_is_under_the_hook_s_timeout(self):
        # Criterion: Claude Code's timeout for the hook is longer than the longest run the check allows itself.
        settings = Path(CHECKS_DIR, "..", "hooks", "claude-settings.json").read_text(encoding="utf-8")
        hooks = json.loads(settings)["hooks"]
        limits = [each["timeout"] for event in ("Stop", "SubagentStop") for group in hooks[event]
                  for each in group["hooks"] if each["command"].endswith("own-checks-at-stop")]
        self.assertEqual(len(limits), 2)
        self.assertLess(STOP_SECONDS, min(limits))


class MachineLock(OwnChecksCase):
    def test_an_old_lock_with_unrelated_files_is_left_alone(self):
        p = self.project
        p.write(".coast-eng-standards/config.json", json.dumps({"own_checks": {"seconds": 1}}))
        lock = Path(p.tmp, "coast-eng-standards-heavy.lock")
        lock.mkdir()
        (lock / "private").write_text("keep")
        os.utime(lock, (1, 1))
        p.touch("src/a.ts")
        self.assertIn("NOT JUDGED", p.stop().stdout)
        self.assertEqual((lock / "private").read_text(), "keep")
        self.assertEqual(p.call_count(), 0)

    def test_two_runs_take_turns(self):
        p = self.project
        p.touch("src/a.ts", session="one")
        p.touch("src/b.ts", session="two")
        results = {}

        def stop(session):
            results[session] = p.stop(session=session, STUB_SLEEP="2")

        threads = [threading.Thread(target=stop, args=(name,)) for name in ("one", "two")]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual([results[name].returncode for name in ("one", "two")], [0, 0])
        with open(p.calls, encoding="utf-8") as handle:
            events = [line.split()[:2] for line in handle if line.strip()]
        self.assertEqual([kind for kind, _ in events], ["start", "end", "start", "end"], "never two runs at once")
        self.assertGreaterEqual(int(events[2][1]), int(events[1][1]))

    def test_a_lock_left_by_a_dead_process_is_broken(self):
        p = self.project
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        lock = os.path.join(p.tmp, "coast-eng-standards-heavy.lock")
        os.makedirs(lock)
        with open(os.path.join(lock, "pid"), "w", encoding="utf-8") as handle:
            handle.write(str(dead.pid))
        p.touch("src/a.ts")
        started = time.time()
        self.assertEqual(p.stop().returncode, 0)
        self.assertLess(time.time() - started, 10)
        self.assertEqual(p.call_count(), 1)
        self.assertFalse(os.path.exists(lock), "released after the run")

    def test_a_live_lock_is_waited_on_until_the_time_limit(self):
        p = self.project
        p.write(".coast-eng-standards/config.json", json.dumps({"own_checks": {"seconds": 2}}))
        lock = os.path.join(p.tmp, "coast-eng-standards-heavy.lock")
        os.makedirs(lock)
        with open(os.path.join(lock, "pid"), "w", encoding="utf-8") as handle:
            handle.write(str(os.getpid()))   # this test process: alive
        p.touch("src/a.ts")
        result = p.stop()
        self.assertEqual(result.returncode, 0)
        self.assertIn("NOT JUDGED", result.stdout)
        self.assertEqual(p.call_count(), 0)


class Range(OwnChecksCase):
    def test_proven_content_passes_at_once_and_unproven_content_runs(self):
        p = self.project
        base = git(p.path, "rev-parse", "HEAD")
        p.write("src/a.ts", "export const a = 3;\n")
        p.touch("src/a.ts")
        self.assertEqual(p.stop().returncode, 0)   # proven at finish time
        git(p.path, "add", "-A")
        git(p.path, "commit", "-q", "-m", "a")
        tip = git(p.path, "rev-parse", "HEAD")
        result = p.own("--range", base, tip)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("own-checks: already proven at finish time (1 file(s))", result.stdout)
        self.assertEqual(p.call_count(), 1)
        # A file no finish-time check saw: the seat runs the checks on the range's files.
        p.write("src/b.ts", "export const b = 4;\n")
        git(p.path, "add", "-A")
        git(p.path, "commit", "-q", "-m", "b")
        later = git(p.path, "rev-parse", "HEAD")
        result = p.own("--range", base, later)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(p.call_count(), 2)
        self.assertEqual(sorted(p.last_files()), ["src/a.ts", "src/b.ts"])
        # Now both are proven.
        self.assertIn("already proven", p.own("--range", base, later).stdout)
        # A failure refuses the push in FAIL lines.
        p.write("src/b.ts", "export const b = 5;\n")
        git(p.path, "add", "-A")
        git(p.path, "commit", "-q", "-m", "b again")
        p.failing()
        result = p.own("--range", later, git(p.path, "rev-parse", "HEAD"))
        self.assertEqual(result.returncode, 1)
        self.assertIn(":0:lint: the lint piece failed on what this push changed", result.stderr)
        self.assertIn("FAIL own-checks", result.stderr)

    def test_a_file_that_differs_from_the_pushed_commit_refuses_and_runs_nothing(self):
        p = self.project
        base = git(p.path, "rev-parse", "HEAD")
        p.write("src/b.ts", "export const b = broken;\n")
        git(p.path, "add", "-A")
        git(p.path, "commit", "-q", "-m", "broken b")
        tip = git(p.path, "rev-parse", "HEAD")
        p.write("src/b.ts", "export const b = 2;\n")   # the fix, not committed
        result = p.own("--range", base, tip)
        self.assertEqual(result.returncode, 1)
        self.assertIn("FAIL own-checks src/b.ts:0:working-tree", result.stderr)
        self.assertEqual(p.call_count(), 0)

    def test_a_range_of_documents_runs_nothing(self):
        p = self.project
        base = git(p.path, "rev-parse", "HEAD")
        p.write("docs/notes.md", "more\n")
        git(p.path, "add", "-A")
        git(p.path, "commit", "-q", "-m", "notes")
        result = p.own("--range", base, git(p.path, "rev-parse", "HEAD"))
        self.assertEqual(result.returncode, 0)
        self.assertIn("no code file changed", result.stdout)
        self.assertEqual(p.call_count(), 0)


class Staged(OwnChecksCase):
    def test_staged_code_runs_once_then_is_proven_and_documents_run_nothing(self):
        p = self.project
        p.write("src/a.ts", "export const a = 5;\n")
        p.write("docs/notes.md", "changed\n")
        git(p.path, "add", "-A")
        result = p.own("--staged")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(p.last_files(), ["src/a.ts"])
        again = p.own("--staged")
        self.assertIn("already proven", again.stdout)
        self.assertEqual(p.call_count(), 1)

    def test_content_the_session_passed_is_not_checked_at_commit(self):
        p = self.project
        p.write("src/a.ts", "export const a = 6;\n")
        p.touch("src/a.ts")
        self.assertEqual(p.stop().returncode, 0)
        git(p.path, "add", "-A")
        self.assertIn("already proven", p.own("--staged").stdout)
        self.assertEqual(p.call_count(), 1)

    def test_a_failure_refuses_the_commit(self):
        p = self.project
        p.write("src/b.ts", "export const b = 7;\n")
        git(p.path, "add", "-A")
        p.failing()
        result = p.own("--staged")
        self.assertEqual(result.returncode, 1)
        self.assertIn("FAIL pre-commit own-checks:0:lint", result.stderr)

    def test_a_partly_staged_file_refuses_and_runs_nothing(self):
        p = self.project
        p.write("src/b.ts", "export const b = 8;\n")
        git(p.path, "add", "-A")
        p.write("src/b.ts", "export const b = 9;\n")
        result = p.own("--staged")
        self.assertEqual(result.returncode, 1)
        self.assertIn("FAIL pre-commit src/b.ts:0:own-checks: this file has changes that are not staged", result.stderr)
        self.assertEqual(p.call_count(), 0)


class NotJudged(OwnChecksCase):
    """A required check that reached no verdict refuses the commit or push, is never cached as a
    pass, names the command that judges it, and leaves the editor session usable."""

    def stage(self, text="export const a = 5;\n"):
        p = self.project
        p.write("src/a.ts", text)
        git(p.path, "add", "src/a.ts")
        return p

    def assert_refused_unjudged(self, result, words, why):
        p = self.project
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("FAIL pre-commit own-checks:0:not-judged: " + words, result.stderr)
        self.assertIn("nothing was judged, so nothing passed. Judge these files with: python3 ", result.stderr)
        self.assertIn("own_checks.py --staged", result.stderr)
        self.assertEqual((p.log()[-1]["result"], p.log()[-1]["why"]), ("not-judged", why))
        self.assertFalse(os.path.exists(os.path.join(p.git_dir, "coast-eng-standards-gate", "own", "passed.json")),
                         "a run that was not judged is never cached as a pass")

    def assert_recovers(self):
        p = self.project
        before = p.call_count()
        retry = p.own("--staged")
        self.assertEqual(retry.returncode, 0, retry.stdout + retry.stderr)
        self.assertEqual(p.call_count(), before + 1, "the retry ran the checks; nothing was cached before it")
        self.assertIn("configured checks passed on 1 staged file(s)", retry.stdout)
        self.assertIn("already proven", p.own("--staged").stdout)

    def test_a_timeout_refuses_the_commit_and_a_retry_recovers(self):
        p = self.stage()
        p.write(".coast-eng-standards/config.json", json.dumps({"own_checks": {"seconds": 2}}))
        result = p.own("--staged", STUB_SLEEP="60")
        self.assert_refused_unjudged(result, "the tests did not finish in 2 s", "timeout")
        self.assertIn("own_checks.seconds in .coast-eng-standards/config.json (2 s)", result.stderr)
        self.assert_recovers()

    def test_a_busy_lock_refuses_the_commit_and_names_the_holder(self):
        p = self.stage()
        p.write(".coast-eng-standards/config.json", json.dumps({"own_checks": {"seconds": 1}}))
        lock = os.path.join(p.tmp, "coast-eng-standards-heavy.lock")
        os.makedirs(lock)
        with open(os.path.join(lock, "pid"), "w", encoding="utf-8") as handle:
            handle.write(str(os.getpid()))
        result = p.own("--staged")
        self.assert_refused_unjudged(result, f"another run (pid {os.getpid()}) held the machine lock", "lock-busy")
        self.assertEqual(p.call_count(), 0)
        self.assertTrue(os.path.isdir(lock), "another run's lock is left alone")
        os.remove(os.path.join(lock, "pid"))
        os.rmdir(lock)
        self.assert_recovers()

    def test_two_commits_at_once_take_turns_and_both_are_judged(self):
        p = self.stage()
        results = []
        threads = [threading.Thread(target=lambda: results.append(p.own("--staged", STUB_SLEEP="1"))) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual([each.returncode for each in results], [0, 0], [each.stderr for each in results])
        with open(p.calls, encoding="utf-8") as handle:
            kinds = [line.split()[0] for line in handle if line.strip()]
        self.assertEqual(kinds[:2], ["start", "end"], "never two runs at once")

    def test_a_missing_hook_refuses_the_commit_with_the_install_step(self):
        p = self.stage()
        env = p.env()
        del env["COAST_STANDARDS_OWN_COMMAND"]
        with tempfile.TemporaryDirectory() as alone:
            # A copy of the checks with no hooks folder beside it: no battery can be found.
            import shutil
            copied = os.path.join(alone, "checks")
            shutil.copytree(CHECKS_DIR, copied, ignore=shutil.ignore_patterns("tests", "__pycache__"))
            result = subprocess.run([sys.executable, os.path.join(copied, "own_checks.py"), "--staged"], cwd=p.path,
                                    capture_output=True, text=True, env=env)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("FAIL pre-commit own-checks:0:not-judged: no pre-push hook was found", result.stderr)
        self.assertIn("Run enforcement/adopt.py from the standards repo", result.stderr)
        self.assertEqual(p.log()[-1]["why"], "no-hook")

    def test_selected_tests_that_ran_nothing_refuse_the_commit(self):
        p = self.stage()
        result = p.own("--staged", STUB_NO_TESTS="1")
        self.assert_refused_unjudged(result, "no selected tests ran", "no-tests")
        self.assertIn("a dated `tests` entry in .coast-eng-standards/rules-exceptions.json", result.stderr)
        self.assert_recovers()

    def test_a_piece_the_battery_could_not_judge_refuses_the_commit(self):
        p = self.stage()
        result = p.own("--staged", STUB_UNJUDGED="no test target is proven for Sources/App/Thing.swift")
        self.assert_refused_unjudged(result, "tests: no test target is proven for Sources/App/Thing.swift", "unjudged")
        self.assert_recovers()

    def test_a_zero_exit_without_every_piece_is_incomplete_not_a_pass(self):
        p = self.stage()
        result = p.own("--staged", STUB_PARTIAL="1")
        self.assert_refused_unjudged(result, "the checks ended without a result for types, tests", "incomplete")
        self.assert_recovers()

    def test_a_battery_stopped_by_a_signal_is_not_judged_and_not_a_failure(self):
        p = self.stage()
        result = p.own("--staged", STUB_STATUS="130")
        self.assert_refused_unjudged(result, "a signal stopped the checks before they ended (status 130)", "interrupted")
        self.assert_recovers()

    def test_a_documented_skip_with_a_reason_is_a_pass(self):
        p = self.stage()
        result = p.own("--staged", STUB_LEGIT_SKIP="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(p.log()[-1]["result"], "pass")

    def test_a_failed_test_refuses_as_a_failure_and_the_fix_recovers(self):
        p = self.stage()
        p.failing()
        result = p.own("--staged")
        self.assertEqual(result.returncode, 1)
        self.assertIn("FAIL pre-commit own-checks:0:lint: the lint piece failed", result.stderr)
        self.assertEqual(p.log()[-1]["result"], "fail")
        p.failing(False)
        self.assert_recovers()

    def test_an_interrupted_run_stops_the_battery_releases_the_lock_and_is_not_judged(self):
        p = self.stage()
        process = subprocess.Popen([sys.executable, OWN_CHECKS, "--staged"], cwd=p.path, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True, env=p.env(STUB_SLEEP="60"))
        deadline = time.time() + 20
        while not os.path.exists(p.calls + ".pid") and time.time() < deadline:
            time.sleep(0.1)
        with open(p.calls + ".pid", encoding="utf-8") as handle:
            battery = int(handle.read())
        process.terminate()
        _out, err = process.communicate(timeout=20)
        self.assertEqual(process.returncode, 2, err)
        self.assertIn("FAIL pre-commit own-checks:0:not-judged: the run was stopped (SIGTERM)", err)
        self.assertFalse(os.path.exists(os.path.join(p.tmp, "coast-eng-standards-heavy.lock")), "the lock is released")
        time.sleep(0.5)
        with self.assertRaises(ProcessLookupError, msg="the battery's process is gone"):
            os.kill(battery, 0)
        self.assertEqual(p.log()[-1]["why"], "interrupted")
        self.assert_recovers()

    def test_an_unjudged_stop_keeps_the_session_usable_and_the_commit_still_refuses(self):
        p = self.project
        p.write(".coast-eng-standards/config.json", json.dumps({"own_checks": {"seconds": 2}}))
        p.write("src/a.ts", "export const a = 6;\n")
        p.touch("src/a.ts")
        result = p.stop(STUB_SLEEP="60")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("own-checks-at-stop: NOT JUDGED — the tests did not finish in 2 s", result.stdout)
        self.assertIn("own_checks.py --worktree", result.stdout)
        self.assertIn("a commit of these files is refused until they are judged", result.stdout)
        git(p.path, "add", "src/a.ts")
        self.assertEqual(p.own("--staged", STUB_SLEEP="60").returncode, 2, "the stop's result was not cached as a pass")
        self.assertEqual(p.stop().returncode, 0)
        self.assertIn("already proven", p.own("--staged").stdout)

    def test_an_unjudged_range_refuses_the_push_with_its_command(self):
        p = self.project
        base = git(p.path, "rev-parse", "HEAD")
        p.write("src/a.ts", "export const a = 7;\n")
        git(p.path, "commit", "-q", "-am", "change")
        tip = git(p.path, "rev-parse", "HEAD")
        result = p.own("--range", base, tip, STUB_NO_TESTS="1")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("FAIL pre-push own-checks:0:not-judged: no selected tests ran", result.stderr)
        self.assertIn(f"own_checks.py --range {base} {tip}", result.stderr)
        self.assertEqual(p.own("--range", base, tip).returncode, 0)

    def test_status_says_a_not_judged_result_passed_nothing(self):
        p = self.stage()
        p.own("--staged", STUB_NO_TESTS="1")
        out = p.own("--status").stdout
        self.assertIn("own-checks: not-judged on 1 file(s)", out)
        self.assertIn("not judged: no-tests. Nothing passed.", out)


class Status(OwnChecksCase):
    def test_status_names_the_last_result(self):
        p = self.project
        self.assertIn("no finish-time check has run", p.own("--status").stdout)
        p.touch("src/a.ts")
        p.failing()
        p.stop()
        out = p.own("--status").stdout
        self.assertIn("own-checks: fail on 1 file(s)", out)
        self.assertIn("failed: lint", out)


if __name__ == "__main__":
    unittest.main()
