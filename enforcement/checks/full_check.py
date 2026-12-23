#!/usr/bin/env python3
"""The whole battery, once per set of commits.

    full_check.py run [--kind main-check|nightly-deploy|local] [--runner TEXT] [--no-record]
    full_check.py may-run tests|types
    full_check.py status

THE RULE. Once the whole test suite or the whole type check has run on a commit, it does not run
whole again on that commit or on any commit that contains it, whether it passed or failed. After
it, only the tests that failed, the tests that have not run yet, and the tests related to the
files changed since may run.

``run`` finds the newest run record (runs.py; any kind) whose commit is HEAD or an ancestor of it:

* HEAD, and it passed: nothing runs and nothing is recorded.
* HEAD, and it failed: the battery runs again ``--since`` that commit with the failed test files.
* an ancestor: the battery runs ``--since`` the ancestor with its failed test files.
* none: the battery runs whole.

The battery is ``sh <hooks dir>/pre-push --full [--since <sha>] [--retry-tests <listing>]``
(``<env prefix>FULL_COMMAND`` replaces the program, for tests). It prints
``gate-time <seat> <seconds> <ok|failed|skipped>`` and ``gate-failed-test <path>`` lines, which
become the record; its whole output is echoed and kept in ``<git dir>/coast-eng-standards-gate/last-full.log``.

``may-run`` is what the session hook ``full-run-once`` asks before an agent starts a whole test
run or a whole type check by hand: exit 0 (allowed, and marked so the next ask is refused) or
exit 2 with the reason and what to run instead.

Stdlib only; shipped into the project's checks directory with the other checks.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import shlex
import subprocess
import sys

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import config as config_table  # noqa: E402
import layout as layout_table  # noqa: E402
import runs  # noqa: E402

LOG_NAME = "last-full.log"
MARKS_NAME = "whole-runs.jsonl"
EXCUSE_SEAT = "full-run-once"
EXCEPTIONS_FILE = "rules-exceptions.json"
RED_LINES = 40
# The seat whose time in a record shows a whole run of each kind took place.
SEAT_OF_KIND = {"tests": "tests", "types": "build"}
FAILURE_MARKERS = ("FAIL", "✕", "× ", "not ok ", "error TS", ": error:", "Test timed out")


# ---------------------------------------------------------------- shared with nightly.py

def short(sha):
    return (sha or "")[:8]


def describe(record):
    """``<sha8> passed|failed: seats (<date>, <runner>)`` — how a record is named in a line."""
    verdict = "passed" if runs.passed(record) else "failed: " + ", ".join(record.get("failed") or [])
    return f"{short(record.get('sha'))} {verdict} ({record.get('date', '?')}, {record.get('runner', '?')})"


def checkout_problem(root, expected=None):
    """Reject a different commit or any source outside it, including non-ignored new files."""
    status, out, _ = runs.git(root, "status", "--porcelain", "--untracked-files=normal")
    if status:
        return "could not check the working tree"
    if out.strip():
        return "tracked files have changes or untracked files are present"
    if expected is not None and (not expected or runs.head_sha(root) != expected):
        return "the checked commit changed or could not be read"
    return None


def excused(root, layout, seat):
    """``(True, line)`` when the exceptions file holds an unexpired entry for ``seat``; ``(False, line
    or None)`` otherwise. The same rules as the pre-push hook's ``excused``: an entry with no
    ``until`` date, or one past it, is not honoured."""
    path = os.path.join(root, layout["state_dir"], EXCEPTIONS_FILE)
    try:
        with open(path, encoding="utf-8") as handle:
            entries = json.load(handle).get("exceptions", [])
    except (OSError, ValueError, AttributeError):
        return False, None
    today = datetime.date.today()
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict) or entry.get("seat") != seat:
            continue
        until = entry.get("until")
        try:
            expires = datetime.date.fromisoformat(until) if until else None
        except (TypeError, ValueError):
            expires = None
        if expires is None:
            return False, "the exception names no 'until' date (YYYY-MM-DD), so it is not honoured"
        if expires < today:
            return False, f"the exception expired {until}, so the rule applies again"
        return True, f"excused by {entry.get('who', 'someone')} until {until} — {entry.get('reason', 'no reason given')}"
    return False, None


# ---------------------------------------------------------------- the battery

def battery_command(root, layout):
    override = layout.env_value("FULL_COMMAND")
    if override:
        return shlex.split(override)
    return ["sh", os.path.join(root, layout.value("hooks_dir"), "pre-push")]


def parse_battery(lines):
    """``(seconds, failed seats, failed test files)`` from the battery's output lines."""
    seconds, failed, tests = {}, [], []
    for line in lines:
        parts = line.strip().split()
        if len(parts) == 4 and parts[0] == "gate-time":
            seat, value, verdict = parts[1], parts[2], parts[3]
            try:
                number = float(value)
            except ValueError:
                number = None
            if verdict in ("ok", "failed") and number is not None:
                seconds[seat] = int(number) if number.is_integer() else round(number, 1)
            if verdict == "failed" and seat not in failed:
                failed.append(seat)
        elif len(parts) >= 2 and parts[0] == "gate-failed-test":
            path = line.strip()[len("gate-failed-test"):].strip()
            if path not in tests:
                tests.append(path)
    return seconds, failed, tests


def run_battery(root, layout, args, append=False):
    """Run the battery with ``args``, echoing and logging; ``(status, lines)``."""
    return stream(root, battery_command(root, layout) + args, LOG_NAME, append=append)


def stream(root, command, log_name, append=False):
    """Run ``command`` in the project, its output echoed as it comes and kept in
    ``<git dir>/coast-eng-standards-gate/<log_name>``; ``(status, lines)``."""
    log_path = runs.gate_path(runs.git_dir(root), log_name)
    lines = []
    with open(log_path, "a" if append else "w", encoding="utf-8") as log:
        try:
            process = subprocess.Popen(command, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       stdin=subprocess.DEVNULL, text=True, env=runs.child_env(), bufsize=1)
        except OSError as error:
            line = f"FAIL full-check {command[0]}:0:start: the command could not start ({error})\n"
            log.write(line)
            print(line, end="")
            return 1, [line]
        for line in process.stdout:
            sys.stdout.write(line)
            sys.stdout.flush()
            log.write(line)
            lines.append(line.rstrip("\n"))
        status = process.wait()
    return status, lines


def failure_lines(lines, limit=RED_LINES):
    seen, out = set(), []
    for line in lines:
        if any(marker in line for marker in FAILURE_MARKERS) and line not in seen:
            seen.add(line)
            out.append(line)
    return out[-limit:]


def write_listing(root, paths):
    path = runs.gate_path(runs.git_dir(root), "retry-tests")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("".join(item + "\n" for item in paths))
    return path


FULL_SEATS = tuple(seat for seat in config_table.SEATS if seat != "own-checks")


def battery_calls(root, prior, head):
    """The battery runs that judge ``head`` against the newest record covering it, as argument lists.

    * No record: the whole battery.
    * A green record: every seat on what changed since it.
    * A red record: each seat that failed there runs again on the whole tree (it is not proven
      by checking only the files changed since), except failed jest or vitest tests, which run
      again by file with the tests the changes since reach. The seats that passed there run on
      what changed since, and not at all when nothing has (the same commit again)."""
    if not prior:
        return [["--full"]]
    since = prior["sha"]
    if runs.passed(prior):
        return [["--full", "--since", since]]
    failed = list(prior.get("failed") or [])
    if "battery" in failed or not failed:
        return [["--full"]]
    failed_tests = prior.get("failed_tests") or []
    whole = [seat for seat in failed if not (seat == "tests" and failed_tests)]
    calls = [["--full", "--seat", ",".join(whole)]] if whole else []
    narrow = [seat for seat in FULL_SEATS if seat not in whole]
    if since == head:
        narrow = ["tests"] if failed_tests and "tests" in failed else []
    if narrow:
        args = ["--full", "--since", since]
        if failed_tests and "tests" in narrow:
            args += ["--retry-tests", write_listing(root, failed_tests)]
        calls.append(args + ["--seat", ",".join(narrow)])
    return calls


def verified_prior(root, records, head):
    """Older runs may have credited an unchecked tree. Keep the history without reusing its verdict."""
    return runs.covering(root, (entry for entry in records if entry.get("checkout_verified") is True
                                and isinstance(entry.get("failed"), list)
                                and (entry["failed"] or entry.get("seconds"))), head)


def run(root, kind="local", runner=None, record=True, extra=None):
    """The whole battery under the rule. Returns ``(status, record)``: status 0 green, 1 red;
    the record is None when nothing ran (HEAD had passed already or the tree is not clean).
    ``extra`` fields go into the record; with ``record`` False the caller records it."""
    layout = layout_table.load(root)
    head = runs.head_sha(root)
    problem = checkout_problem(root, head or "")
    if problem:
        print(f"FAIL full-check HEAD:0:dirty: {problem}", file=sys.stderr)
        return 1, None
    table = runs.load_config(root)
    prior = verified_prior(root, runs.records(root, fetch=True, table=table), head)
    since, retry = None, False
    if prior and prior.get("sha") == head and runs.passed(prior):
        print(f"full-check: {short(head)} already passed ({prior.get('date', '?')}, {prior.get('runner', '?')})")
        return 0, None
    if prior:
        since, retry = prior["sha"], not runs.passed(prior)
        print(f"full-check: {short(head)} — the last run on record is {describe(prior)}; "
              f"running what changed since it and what failed there")
    else:
        print(f"full-check: {short(head)} — no run on record for this commit or its ancestors; the whole battery runs")
    lines, incomplete = [], False
    for index, args in enumerate(battery_calls(root, prior, head)):
        call_status, call_lines = run_battery(root, layout, args, append=index > 0)
        measured, errors, _ = parse_battery(call_lines)
        if not errors and (call_status or not measured):
            incomplete = True
            if not call_status:
                print("FAIL full-check HEAD:0:empty: the command reported no completed checks", file=sys.stderr)
        lines += call_lines
        problem = checkout_problem(root, head)
        if problem:
            print(f"FAIL full-check HEAD:0:dirty: {problem} during verification", file=sys.stderr)
            return 1, None
    seconds, failed, failed_tests = parse_battery(lines)
    if incomplete and "battery" not in failed:
        failed.append("battery")   # Retry in full even if a different invocation named a failure.
    result = {"kind": kind, "sha": head, "checkout_verified": True, "since": since, "runner": runner or "local",
              "first_try": not failed and not retry, "failed": failed, "seconds": seconds,
              "failed_tests": failed_tests, "deployed": None,
              # Fix attempts belong to one commit: a new commit from the builder gets a fresh set.
              "fix_attempts": int(prior.get("fix_attempts") or 0)
              if prior and prior.get("sha") == head and not runs.passed(prior) else 0,
              "note": ""}
    result.update(extra or {})
    if record:
        result, note = runs.record(root, result)
        print(note)
    if failed:
        print(f"full-check: RED. {', '.join(failed)}")
        for line in failure_lines(lines):
            print(line)
        return 1, result
    print(f"full-check: {short(head)} green")
    return 0, result


# ---------------------------------------------------------------- may-run

def marks_file(root):
    return runs.gate_path(runs.common_dir(root), MARKS_NAME)


def marks(root):
    try:
        with open(marks_file(root), encoding="utf-8") as handle:
            return runs.parse_lines(handle.read())
    except OSError:
        return []


def platform_of(root, layout):
    value = layout.env_value("PLATFORM")
    if value:
        return value.strip()
    try:
        with open(os.path.join(root, layout.state_file("platform")), encoding="utf-8") as handle:
            return handle.read().strip()
    except OSError:
        return ""


def related_command(root, layout, files):
    """The related-tests command for the project's runner over ``files``."""
    listing = " ".join(shlex.quote(path) for path in files[:20]) + (" …" if len(files) > 20 else "")
    platform = platform_of(root, layout)
    if platform in ("web", "react-native"):
        try:
            with open(os.path.join(root, "package.json"), encoding="utf-8") as handle:
                package = json.load(handle)
        except (OSError, ValueError):
            package = {}
        names = {**(package.get("dependencies") or {}), **(package.get("devDependencies") or {})}
        if "vitest" in names:
            return f"npx vitest related --run --passWithNoTests {listing}"
        return f"npx jest --findRelatedTests {listing}"
    if platform == "python":
        return f"python3 -m pytest <the test files that import: {listing}>"
    if platform in ("ios", "macos"):
        return (f"swift test --filter <the test targets that depend on: {listing}> (for an Xcode project, xcodebuild test "
                "-only-testing:<Target> for the test targets xcode_graph.py select names)")
    if platform == "android":
        return f"./gradlew :<module>:test for the modules that own: {listing}"
    return f"the project's related-tests command over: {listing}"


def instead(root, layout, kind, sha):
    """What to run in place of a whole run of ``kind``, for the work since ``sha``."""
    if kind == "types":
        return ("Instead: end your turn. The finish-time check (own-checks-at-stop) type-checks what this "
                "session changed, incrementally.")
    changed = (runs.git_out(root, "diff", "--name-only", sha) or "").split()
    record = runs.covering(root, runs.records(root), sha) or {}
    failed = record.get("failed_tests") or []
    lines = ["Instead, run only:"]
    if failed:
        lines.append("  the test files that failed there: " + " ".join(failed))
    if changed:
        lines.append(f"  the tests related to the {len(changed)} file(s) changed since {short(sha)}: "
                     + related_command(root, layout, changed))
    if not failed and not changed:
        lines.append("  nothing: no test failed there and no file changed since.")
    return "\n".join(lines)


def refusal(root, layout, kind, sha, source):
    """The reason ``may-run`` refuses, with what to run instead."""
    return (f"full-run-once: a whole {'test run' if kind == 'tests' else 'type check'} is already on record for "
            f"{source}. Once the whole {kind} ran on a commit, it does not run whole again on that commit or any "
            "commit that contains it, whether it passed or failed.\n" + instead(root, layout, kind, sha))


def may_run(root, kind):
    """``(status, text)``: 0 allowed (and marked), 2 refused with the reason."""
    layout = layout_table.load(root)
    head = runs.head_sha(root)
    ok, excuse = excused(root, layout, EXCUSE_SEAT)
    if ok:
        mark(root, kind, head)
        return 0, f"full-run-once: let through — {excuse}"
    status, text = judge(root, layout, kind, head)
    if status == 0:
        mark(root, kind, head)
    if excuse:   # an excuse that is not honoured is said aloud, the way the push gate says it
        text = (text + "\n" if text else "") + f"full-run-once: {excuse}"
    return status, text


def judge(root, layout, kind, head):
    """The rule without the excuse: ``(0, "")`` or ``(2, reason)``."""
    table = runs.load_config(root)
    where = (table.get("full_checks") or {}).get("where", "push")
    branch = runs.branch_name(root, table)
    remote = runs.remote_name(root)
    has_branch = any(runs.git_out(root, "rev-parse", "--verify", "-q", ref) for ref in
                     ([runs.tracking_ref(remote, branch)] if remote else []) + [f"refs/heads/{branch}"])
    if where == "after-merge" and has_branch:
        return 2, (f"full-run-once: full_checks.where is after-merge and the records branch {branch} exists: the whole "
                   f"{kind} run belongs to the runner after the merge, not to this session.\n"
                   + instead(root, layout, kind, head))
    seat = SEAT_OF_KIND[kind]
    for record in runs.records(root):
        if seat in (record.get("seconds") or {}) and record.get("sha") and (
                record["sha"] == head or runs.is_ancestor(root, record["sha"], head)):
            return 2, refusal(root, layout, kind, record["sha"], f"{describe(record)}, kind {record.get('kind')}")
    for entry in reversed(marks(root)):
        sha = entry.get("sha")
        if entry.get("kind") == kind and sha and (sha == head or runs.is_ancestor(root, sha, head)):
            return 2, refusal(root, layout, kind, sha, f"{short(sha)} (run here {entry.get('date', '?')})")
    return 0, ""


def mark(root, kind, sha):
    with open(marks_file(root), "a", encoding="utf-8") as handle:
        handle.write(json.dumps({"kind": kind, "sha": sha, "date": runs.now_iso()}) + "\n")


# ---------------------------------------------------------------- status

def status_lines(root):
    head = runs.head_sha(root)
    record = verified_prior(root, runs.records(root), head)
    if not record:
        return [f"full-check: no verified run on record for {short(head)} or its ancestors.",
                "full-check: the next run of the whole battery runs every seat."]
    distance = runs.git_out(root, "rev-list", "--count", f"{record['sha']}..{head}") or "?"
    where = "this commit" if record["sha"] == head else f"{distance} commit(s) before HEAD"
    return [f"full-check: {describe(record)}, kind {record.get('kind')}, on {where}.",
            "full-check: " + ("nothing to run on this commit." if record["sha"] == head and runs.passed(record)
                              else "the next run takes only what changed since it and what failed there.")]


# ---------------------------------------------------------------- the command line

def main(argv=None):
    parser = argparse.ArgumentParser(prog="full_check.py", description="The whole battery, once per set of commits.")
    sub = parser.add_subparsers(dest="command", required=True)
    run_parser = sub.add_parser("run")
    run_parser.add_argument("--kind", choices=runs.KINDS, default="local")
    run_parser.add_argument("--runner")
    run_parser.add_argument("--no-record", action="store_true")
    may = sub.add_parser("may-run")
    may.add_argument("kind", choices=sorted(SEAT_OF_KIND))
    sub.add_parser("status")
    args = parser.parse_args(argv)
    root = runs.project_root()
    if not root:
        print("full-check: not inside a git checkout", file=sys.stderr)
        return 1
    if args.command == "run":
        status, _ = run(root, kind=args.kind, runner=args.runner, record=not args.no_record)
        return status
    if args.command == "may-run":
        status, text = may_run(root, args.kind)
        if text:
            print(text, file=sys.stderr if status else sys.stdout)
        return status
    print("\n".join(status_lines(root)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
