#!/usr/bin/env python3
"""The run records: one JSON line for every time the whole battery ran, kept on a branch of
their own (``runs.branch`` in the config, ``coast-eng-standards-runs`` by default) and in a local file.

    runs.py record --json '<object>' [--no-push]
    runs.py report [--last N] [--kind K] [--json] [--offline]

A record::

    {"v": 1, "project": "<owner.product or the repository folder>",
     "kind": "main-check" | "nightly-deploy" | "local",
     "sha": "<full sha>", "since": "<sha or null>", "date": "<UTC ISO 8601>", "runner": "<text>",
     "first_try": true|false, "failed": ["tests", ...], "seconds": {"build": 58, ...},
     "failed_tests": ["tests/a.test.ts", ...], "deployed": true|false|null, "fix_attempts": 0, "note": ""}

The branch is an orphan that holds only ``runs.jsonl``, so no record ever lands on the default
branch or starts a check. ``record`` appends to ``<git common dir>/coast-eng-standards-gate/runs.jsonl`` and
then writes the branch with git plumbing (hash-object, mktree, commit-tree, push): it never
checks the branch out and never touches the working tree, the index or HEAD. A push that fails
is one line and exit 0; the local line is kept and goes out with the next record.

``records(root)`` is the reader full_check.py and nightly.py import: the branch as fetched and
the local file, de-duplicated, newest first.

Stdlib only; shipped into the project's checks directory with the other checks. Every helper the
three team-model modules share (the git call, the project root, the remote, the default branch)
lives here once.
"""

from __future__ import annotations

import argparse
import calendar
import datetime
import json
import os
import statistics
import subprocess
import sys

sys.dont_write_bytecode = True   # the project's tree stays clean: no __pycache__ beside the checks

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import config as config_table  # noqa: E402
import layout as layout_table  # noqa: E402

VERSION = 1
KINDS = ("main-check", "nightly-deploy", "local")
FILE_NAME = "runs.jsonl"
GATE_DIR = "coast-eng-standards-gate"
PUSH_RETRIES = 3
# The variables that point git at another repository; a hook that calls us has them set.
LOCATION_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY",
                 "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_PREFIX", "GIT_NAMESPACE")
# The identity a record commit carries when the checkout has none configured (a fresh CI runner).
FALLBACK_IDENTITY = {"GIT_AUTHOR_NAME": "Coast Engineering Standards", "GIT_AUTHOR_EMAIL": "runs@coast-eng-standards.invalid",
                     "GIT_COMMITTER_NAME": "Coast Engineering Standards", "GIT_COMMITTER_EMAIL": "runs@coast-eng-standards.invalid"}


# ---------------------------------------------------------------- the shared helpers

def child_env(**extra):
    env = {key: value for key, value in os.environ.items() if key not in LOCATION_VARS}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.update(extra)
    return env


def git(root, *args, stdin=None, timeout=60, env=None):
    """``(status, stdout, stderr)``; status is None when git could not run or timed out."""
    try:
        done = subprocess.run(["git", *args], cwd=root, input=stdin, capture_output=True, text=True,
                              env=env or child_env(), timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as error:
        return None, "", str(error)
    return done.returncode, done.stdout, done.stderr


def git_out(root, *args, timeout=60):
    """The trimmed output of a git call that succeeded, else None."""
    status, out, _ = git(root, *args, timeout=timeout)
    return out.strip() if status == 0 else None


def project_root(start=None):
    """The top of the checkout the current directory (or ``start``) is in, or None outside one."""
    return git_out(start or os.getcwd(), "rev-parse", "--show-toplevel")


def git_dir(root):
    return git_out(root, "rev-parse", "--absolute-git-dir")


def common_dir(root):
    return git_out(root, "rev-parse", "--path-format=absolute", "--git-common-dir")


def gate_path(directory, name):
    """A file under ``<directory>/coast-eng-standards-gate/``, the folder made when it is missing."""
    folder = os.path.join(directory, GATE_DIR)
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, name)


def remote_name(root):
    """``origin`` when it exists, else the first remote, else None (local records only)."""
    remotes = (git_out(root, "remote") or "").split()
    if not remotes:
        return None
    return "origin" if "origin" in remotes else remotes[0]


def default_branch(root, remote=None):
    """The remote's default branch: its HEAD as fetched, else as the remote says, else ``main``."""
    remote = remote if remote is not None else remote_name(root)
    if remote:
        head = git_out(root, "symbolic-ref", "--short", f"refs/remotes/{remote}/HEAD")
        if head and head.startswith(remote + "/"):
            return head[len(remote) + 1:]
        status, out, _ = git(root, "ls-remote", "--symref", remote, "HEAD", timeout=30)
        for line in (out or "").splitlines() if status == 0 else []:
            if line.startswith("ref: refs/heads/") and line.endswith("\tHEAD"):
                return line[len("ref: refs/heads/"):-len("\tHEAD")]
    return "main"


def head_sha(root):
    return git_out(root, "rev-parse", "HEAD")


def is_ancestor(root, older, newer):
    status, _, _ = git(root, "merge-base", "--is-ancestor", older, newer)
    return status == 0


def project_name(root, table):
    return (table.get("owner") or {}).get("product") or os.path.basename(root)


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_config(root):
    """The project's config, or the shipped defaults when the project's file refuses to load
    (the records are not this module's place to refuse a config)."""
    try:
        return config_table.load(root)
    except config_table.ConfigError:
        return config_table.defaults()


# ---------------------------------------------------------------- reading

def canonical(record):
    return json.dumps(record, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def parse_lines(text):
    out = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict):
            out.append(record)
    return out


def local_file(root):
    return gate_path(common_dir(root), FILE_NAME)


def read_local(root):
    try:
        with open(local_file(root), encoding="utf-8") as handle:
            return parse_lines(handle.read())
    except OSError:
        return []


def branch_name(root, table=None):
    return ((table or load_config(root)).get("runs") or {}).get("branch") or "coast-eng-standards-runs"


def tracking_ref(remote, branch):
    return f"refs/remotes/{remote}/{branch}"


def fetch_branch(root, remote, branch):
    """Fetch the records branch into its tracking ref; False when the remote has no such branch."""
    status, _, _ = git(root, "fetch", "--quiet", remote, f"+refs/heads/{branch}:{tracking_ref(remote, branch)}",
                       timeout=60)
    return status == 0


def read_branch(root, remote, branch):
    """The records on the branch as last fetched, and the commit they came from (None when absent)."""
    if not remote:
        return [], None
    tip = git_out(root, "rev-parse", "--verify", "-q", tracking_ref(remote, branch))
    if not tip:
        return [], None
    status, out, _ = git(root, "show", f"{tip}:{FILE_NAME}")
    return (parse_lines(out) if status == 0 else []), tip


def merged(*groups):
    """The records of every group, each once, in the order first seen."""
    seen, out = set(), []
    for group in groups:
        for record in group:
            key = canonical(record)
            if key not in seen:
                seen.add(key)
                out.append(record)
    return out


def records(root, fetch=False, table=None):
    """Every record (the branch as fetched merged with the local file), newest first. ``fetch``
    fetches the branch first, quietly; a failed fetch reads what was fetched before."""
    table = table or load_config(root)
    remote, branch = remote_name(root), branch_name(root, table)
    if fetch and remote:
        fetch_branch(root, remote, branch)
    on_branch, _ = read_branch(root, remote, branch)
    combined = merged(on_branch, read_local(root))
    order = sorted(range(len(combined)), key=lambda index: (str(combined[index].get("date", "")), index), reverse=True)
    return [combined[index] for index in order]


def passed(record):
    return not record.get("failed")


def covering(root, all_records, sha):
    """The newest record whose sha is ``sha`` or one of its ancestors, or None."""
    checked = {}
    for record in all_records:
        candidate = record.get("sha")
        if not candidate:
            continue
        if candidate not in checked:
            checked[candidate] = candidate == sha or is_ancestor(root, candidate, sha)
        if checked[candidate]:
            return record
    return None


# ---------------------------------------------------------------- writing

def normalise(record, root, table):
    """The record with every field present, in the documented order."""
    out = {"v": VERSION, "project": project_name(root, table), "kind": "local", "sha": head_sha(root),
           "since": None, "date": now_iso(), "runner": "local", "first_try": True, "failed": [],
           "seconds": {}, "failed_tests": [], "deployed": None, "fix_attempts": 0, "note": ""}
    out.update({key: value for key, value in record.items() if value is not None or key in ("since", "deployed")})
    if out["kind"] not in KINDS:
        raise ValueError(f"kind is one of {', '.join(KINDS)}, not {out['kind']!r}")
    return out


def identity_env(root):
    """The child environment for commit-tree: the checkout's identity, or a neutral one."""
    if git_out(root, "config", "user.email") and git_out(root, "config", "user.name"):
        return child_env()
    return child_env(**{key: os.environ.get(key) or value for key, value in FALLBACK_IDENTITY.items()})


def branch_commit(root, remote, branch, local_records):
    """A commit holding the branch's records plus every local one it lacks, on top of the branch
    as fetched (an orphan when the branch is new). None when nothing is missing or git failed."""
    on_branch, parent = read_branch(root, remote, branch)
    keys = {canonical(record) for record in on_branch}
    missing = [record for record in local_records if canonical(record) not in keys]
    if not missing and parent:
        return None, 0
    text = "".join(canonical(record) + "\n" for record in on_branch + missing)
    status, blob, _ = git(root, "hash-object", "-w", "--stdin", stdin=text)
    if status != 0:
        return None, -1
    status, tree, _ = git(root, "mktree", stdin=f"100644 blob {blob.strip()}\t{FILE_NAME}\n")
    if status != 0:
        return None, -1
    args = ["commit-tree", "--no-gpg-sign", tree.strip(), "-m", f"run records: {len(missing)} new"]
    if parent:
        args[2:2] = ["-p", parent]
    status, commit, _ = git(root, *args, env=identity_env(root))
    if status != 0:
        return None, -1
    return commit.strip(), len(missing)


def push_records(root, table=None):
    """Send every local record the branch lacks. Returns the one line to print."""
    table = table or load_config(root)
    remote, branch = remote_name(root), branch_name(root, table)
    if not remote:
        return "runs: no remote — the record is kept in the local file only"
    local = read_local(root)
    for _attempt in range(1 + PUSH_RETRIES):
        fetch_branch(root, remote, branch)
        commit, count = branch_commit(root, remote, branch, local)
        if count == 0 and commit is None:
            return f"runs: {branch} already holds every record"
        if commit is None:
            return f"runs: the record could not be written to {branch}; it is kept locally and goes with the next one"
        status, _, _ = git(root, "push", "--quiet", remote, f"{commit}:refs/heads/{branch}", timeout=120)
        if status == 0:
            git(root, "update-ref", tracking_ref(remote, branch), commit)
            return f"runs: recorded on {remote}/{branch} ({count} record(s))"
    return (f"runs: the push to {remote}/{branch} was refused {1 + PUSH_RETRIES} times; "
            "the record is kept locally and goes with the next one")


def record(root, obj, push=True):
    """Append ``obj`` (normalised) to the local file and, when ``push``, to the branch.
    Returns ``(record, note)``; never raises for a failed push."""
    table = load_config(root)
    full = normalise(obj, root, table)
    with open(local_file(root), "a", encoding="utf-8") as handle:
        handle.write(canonical(full) + "\n")
    note = push_records(root, table) if push else "runs: recorded locally (--no-push)"
    return full, note


# ---------------------------------------------------------------- the report

def month_of(record):
    return str(record.get("date", ""))[:7]


def checks_ran(record):
    """A record of a deploy that ran no check (the commit had passed already) counts in no rate."""
    return bool(record.get("seconds")) or bool(record.get("failed"))


ALLOWANCE_HOURS = {"xcode-cloud": 25}
"""The free hours a month of a runner that has a fixed allowance."""


def pace(hours_so_far, today):
    """Hours at the end of the month if the rest of it goes like the days so far."""
    days = calendar.monthrange(today.year, today.month)[1]
    return round(hours_so_far * days / today.day, 1)


def summary(all_records, last=10, kind=None, month=None, today=None):
    """The numbers the report prints, as a dict."""
    today = today or datetime.datetime.now(datetime.timezone.utc).date()
    month = month or today.strftime("%Y-%m")
    of_kind = [rec for rec in all_records if checks_ran(rec) and (kind is None or rec.get("kind") == kind)]
    chosen = of_kind[:last] if last else of_kind
    first_try = sum(1 for rec in chosen if rec.get("first_try") and passed(rec))
    failures = {}
    times = {}
    for rec in chosen:
        for seat in rec.get("failed") or []:
            failures[seat] = failures.get(seat, 0) + 1
        for seat, seconds in (rec.get("seconds") or {}).items():
            if isinstance(seconds, (int, float)) and not isinstance(seconds, bool):
                times.setdefault(seat, []).append(seconds)
    hours = {}
    for rec in of_kind:
        if month_of(rec) == month:
            total = sum(value for value in (rec.get("seconds") or {}).values()
                        if isinstance(value, (int, float)) and not isinstance(value, bool))
            runner = rec.get("runner") or "unknown"
            hours[runner] = hours.get(runner, 0) + total
    return {
        "runs": len(chosen), "of": len(of_kind), "kind": kind, "first_try": first_try,
        "rate": round(100 * first_try / len(chosen)) if chosen else None,
        "failed": dict(sorted(failures.items(), key=lambda item: (-item[1], item[0]))),
        "seconds": {seat: {"median": statistics.median(values), "worst": max(values)} for seat, values in sorted(times.items())},
        "month": month,
        "hours": {runner: round(seconds / 3600, 1) for runner, seconds in sorted(hours.items())},
        "on_pace": {runner: {"hours": pace(seconds / 3600, today), "allowance": ALLOWANCE_HOURS.get(runner)}
                    for runner, seconds in sorted(hours.items()) if month == today.strftime("%Y-%m")},
    }


def number(value):
    return f"{value:g}" if isinstance(value, float) else str(value)


def report_text(numbers):
    kind = numbers["kind"] or "every kind"
    lines = [f"Runs: {numbers['runs']} (the newest of {numbers['of']}, {kind})"]
    if numbers["runs"]:
        lines.append(f"First-try passes: {numbers['first_try']} of {numbers['runs']} ({numbers['rate']}%)")
    if numbers["failed"]:
        lines.append("Failed checks:")
        width = max(len(seat) for seat in numbers["failed"])
        lines += [f"  {seat.ljust(width)}  {count}" for seat, count in numbers["failed"].items()]
    else:
        lines.append("Failed checks: none")
    if numbers["seconds"]:
        width = max(8, *(len(seat) for seat in numbers["seconds"]))
        lines.append(f"  {'seconds'.ljust(width)}  {'median':>7}  {'worst':>7}")
        lines += [f"  {seat.ljust(width)}  {number(row['median']):>7}  {number(row['worst']):>7}"
                  for seat, row in numbers["seconds"].items()]
    lines.append(f"Hours per runner in {numbers['month']}:" + ("" if numbers["hours"] else " none"))
    if numbers["hours"]:
        width = max(len(runner) for runner in numbers["hours"])
        for runner, hours in numbers["hours"].items():
            line = f"  {runner.ljust(width)}  {hours:.1f}"
            ahead = numbers.get("on_pace", {}).get(runner)
            if ahead:
                line += f"  (on pace for {ahead['hours']:.1f} by the month's end"
                if ahead["allowance"]:
                    line += f", of {ahead['allowance']} free"
                    if ahead["hours"] > ahead["allowance"]:
                        line += "; OVER the free hours at this pace"
                line += ")"
            lines.append(line)
    return "\n".join(lines)


# ---------------------------------------------------------------- the command line

def main(argv=None):
    parser = argparse.ArgumentParser(prog="runs.py", description="The run records of the whole battery.")
    sub = parser.add_subparsers(dest="command", required=True)
    rec = sub.add_parser("record", help="append one record locally and to the records branch")
    rec.add_argument("--json", required=True, help="the record, one JSON object")
    rec.add_argument("--no-push", action="store_true", help="keep it in the local file only")
    rep = sub.add_parser("report", help="the first-try rate, the failures, the times, the hours")
    rep.add_argument("--last", type=int, default=10)
    rep.add_argument("--kind", choices=KINDS)
    rep.add_argument("--json", action="store_true")
    rep.add_argument("--offline", action="store_true", help="read the branch as last fetched")
    args = parser.parse_args(argv)
    root = project_root()
    if not root:
        print("runs: not inside a git checkout", file=sys.stderr)
        return 1
    if args.command == "record":
        try:
            obj = json.loads(args.json)
        except ValueError as error:
            print(f"runs: --json is not JSON ({error})", file=sys.stderr)
            return 1
        if not isinstance(obj, dict):
            print("runs: --json must be one JSON object", file=sys.stderr)
            return 1
        try:
            _, note = record(root, obj, push=not args.no_push)
        except ValueError as error:
            print(f"runs: {error}", file=sys.stderr)
            return 1
        print(note)
        return 0
    numbers = summary(records(root, fetch=not args.offline), last=args.last, kind=args.kind)
    print(json.dumps(numbers, indent=2) if args.json else report_text(numbers))
    return 0


if __name__ == "__main__":
    sys.exit(main())
