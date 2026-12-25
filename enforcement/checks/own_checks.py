#!/usr/bin/env python3
"""The finish-time check: format, lint, types and the related tests on what an agent changed,
run when the agent ends its turn, and the push seat that trusts what it already proved.

    own_checks.py --stop                 the session hook's entry (Stop, SubagentStop); the event JSON on stdin
    own_checks.py --touched              record the file an edit tool touched (PostToolUse); the event JSON on stdin
    own_checks.py --range <base> <tip>   the push's own-checks seat (full_checks.where = after-merge)
    own_checks.py --worktree             direct run on unstaged, staged and untracked code, without an editor hook
    own_checks.py --staged               the pre-commit hook's run on the staged code files
    own_checks.py --status               the last result in this checkout

Exit codes of ``--range``, ``--worktree`` and ``--staged``: 0 the checks passed (or nothing needed
one), 1 a check failed, 2 NOT JUDGED. A run that reached no verdict is never a pass and is never
cached: the commit or push it guards is refused, with the reason and the command that judges it.

The checks themselves are the pre-push hook's ``--own`` mode (one home for each platform's
commands); this file decides WHAT is checked and WHEN, and keeps the results.

``--touched`` appends the edited file's repo-relative path to
``<git dir>/coast-eng-standards-gate/own/<session_id>[.<agent_id>].touched``. Claude Code gives every hook
``session_id``, ``transcript_path``, ``cwd`` and ``hook_event_name`` on stdin, and inside a
subagent also ``agent_id`` and ``agent_type``; the edit tools give ``tool_input.file_path``.

``--stop`` takes the files this session touched (on SubagentStop: the files this agent touched)
that still exist and that the scanner's path classes call code (``scope.py``'s own test: not
docs, plans, design bundles, generated files, prose, the checks or a manifest). None: exit 0.
Their fingerprint (sha256 over the sorted paths and content hashes) is compared with this
session's last results: the last fingerprint that passed exits 0 without running anything, the
last one that failed exits 2 with the stored lines without running again, while nothing else in
the tree has changed either. Otherwise the machine
lock is taken and ``pre-push --own <listing>`` runs. ``own_checks.seconds`` limits its tests, counted
from the battery's ``gate-tests-start`` line; format, lint and the build are not counted:

* pass: exit 0, and each path and content hash joins this checkout’s ``passed.json`` for the current inputs;
* fail: exit 2 with one line per failing piece, the failure lines and the closing sentence on
  stderr. On Stop, exit 2 "Prevents Claude from stopping, continues the conversation" and Claude
  receives stderr; on SubagentStop it "Prevents the subagent from stopping" (Anthropic's hooks
  reference, https://code.claude.com/docs/en/hooks). ``stop_hook_active`` does not excuse a
  turn: a turn the hook continued is checked again, and Claude Code ends the turn by itself
  after 8 consecutive stop-hook blocks;
* not judged: exit 0, and stdout says NOT JUDGED with the reason and the command that judges
  the files. The session stays usable; the commit of those files is what refuses. The causes: the
  tests passed the time limit (the run's process group is killed), the whole run passed what a turn's
  end may take (``STOP_SECONDS``, so the hook ends inside its own timeout; a commit and a push have no
  such limit), another run held the machine lock for ``own_checks.seconds``, a signal stopped this run or the battery, no pre-push hook was found, the selected tests
  ran nothing (``gate-no-tests``), the battery named a piece it could not judge
  (``gate-unjudged <piece> <why>``), or it ended without a ``gate-time`` line for each of format,
  lint, types and tests.

HUP, INT and TERM end a run cleanly: the battery's process group is killed, the lock is released
and the result is recorded as not judged.

The machine lock is the directory ``<temp prefix>heavy.lock`` in the system temp folder, holding
the holder's pid; a lock whose pid is dead is broken. It makes the type checks and test runs of
several sessions on one machine run one at a time.

``--range`` takes the files the pushed range changed that exist at its tip, filtered the same
way. When every path and digest matches a pass with the same checkout inputs the seat passes at once;
otherwise it runs ``pre-push --own`` on them (same lock, same limit) and exits 1 on a failure.

Every run appends one JSON line to ``<git common dir>/coast-eng-standards-gate/own-checks.jsonl``:
``{"date", "session", "files", "result": pass|fail|cached-pass|cached-fail|not-judged, "failed", "seconds"}``,
and ``"why"`` on a not-judged line (timeout, turn-limit, lock-busy, interrupted, no-hook, no-tests, unjudged, incomplete).

``<prefix>OWN_COMMAND`` (the layout's env prefix, ``COAST_STANDARDS_`` by default) replaces the battery
command ``sh <hooks dir>/pre-push`` (the tests use it). GOVERNING: agents never edit the files
that define their own checks. Stdlib only.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import layout as _layout  # noqa: E402 — the one table of the paths the layer names, beside this file
import config as _config  # noqa: E402 — the one loader of the project's config, beside this file

HOOK_ID = "own-checks-at-stop"
CLOSING = f"{HOOK_ID}: fix these, or say plainly which you could not fix and why, then finish."
MOST_LINES = 60
GATE_TIME = re.compile(r"^gate-time (\S+) (\d+) (ok|failed|skipped)\s*$")
GATE_UNJUDGED = re.compile(r"^gate-unjudged (\S+) (.*\S)\s*$")
TESTS_START = "gate-tests-start"   # the battery's line when its tests start: the time limit counts from here
# The longest a turn's end may take, waits and builds included: under the 900 s Claude Code gives the hook
# (hooks/claude-settings.json), so the run is recorded and its processes end before Claude Code stops it.
STOP_SECONDS = 840
PIECES = ("format", "lint", "types", "tests")   # a finished battery prints one gate-time line for each
STOPPED_STATUSES = (129, 130, 143)             # a shell that ended on HUP, INT or TERM


class Interrupted(Exception):
    """HUP, INT or TERM reached this run: the battery is stopped, the lock released, nothing judged."""


def stop_on_signal(number, _frame):
    for each in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
        signal.signal(each, signal.SIG_IGN)   # one signal is enough; the cleanup then runs to its end
    raise Interrupted(signal.Signals(number).name)


def catch_signals():
    for each in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
        signal.signal(each, stop_on_signal)


# ---------------------------------------------------------------- where things are


def git(root, *args):
    done = subprocess.run(["git", "-c", "core.quotePath=false", *args], cwd=root, capture_output=True)
    return done.stdout.decode("utf-8", "replace") if done.returncode == 0 else None


def repo_root(cwd):
    if not cwd or not os.path.isdir(cwd):
        return None
    out = git(cwd, "rev-parse", "--show-toplevel")
    return out.strip() if out and out.strip() else None


def git_dirs(root):
    """(this worktree's git dir, the repository's common git dir), both absolute."""
    own = (git(root, "rev-parse", "--absolute-git-dir") or "").strip()
    common = (git(root, "rev-parse", "--git-common-dir") or "").strip()
    return own, os.path.normpath(os.path.join(root, common)) if common else own


class Checkout:
    """One checkout: its root, layout, platform, state folders and settings."""

    def __init__(self, root):
        self.root = root
        self.layout = _layout.load(root)
        self.git_dir, self.common_dir = git_dirs(root)
        self.own_dir = os.path.join(self.git_dir, "coast-eng-standards-gate", "own")
        self.shared_dir = os.path.join(self.common_dir, "coast-eng-standards-gate")
        try:
            table = _config.load(root)
        except _config.ConfigError:
            table = _config.defaults()
        self.seconds = int((table.get("own_checks") or {}).get("seconds", 600))
        self.platform = self._platform()

    def _platform(self):
        try:
            with open(os.path.join(self.root, self.layout.state_file("platform")), encoding="utf-8") as handle:
                words = handle.readline().split()
            if words:
                return words[0]
        except OSError:
            pass
        return self.layout.env_value("PLATFORM")

    def pre_push(self):
        """The hook that holds the commands: the project's installed one, else the one beside these checks."""
        for candidate in (os.path.join(self.root, self.layout.value("hooks_dir"), "pre-push"),
                          os.path.join(HERE, "..", "hooks", "pre-push")):
            if os.path.isfile(candidate):
                return os.path.normpath(candidate)
        return None

    def battery(self):
        override = self.layout.env_value("OWN_COMMAND")
        if override:
            return shlex.split(override)
        hook = self.pre_push()
        return ["sh", hook] if hook else None

    def code_paths(self, paths):
        """The paths the scanner's classes call code (scope.py's test), in order, once each."""
        if not self.platform:
            return []
        os.chdir(self.root)
        import check_rules  # noqa: E402 — imported here: it reads the layout of the working directory
        import scope  # noqa: E402
        _signatures, table = check_rules.load_tables(self.platform)
        lists = scope.scope_lists()
        seen, kept = set(), []
        for path in paths:
            if path not in seen and scope.classify(table, path, *lists) == "code":
                seen.add(path)
                kept.append(path)
        return kept


def safe_name(text):
    return re.sub(r"[^A-Za-z0-9._-]", "_", str(text)) or "session"


def session_key(event):
    key = safe_name(event.get("session_id") or "session")
    if event.get("agent_id"):
        key += "." + safe_name(event["agent_id"])
    return key


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def file_hash(root, path):
    with open(os.path.join(root, path), "rb") as handle:
        return sha256_bytes(handle.read())


def fingerprint(hashes):
    return sha256_bytes(json.dumps(sorted(hashes.items())).encode("utf-8"))


DEPENDENCY_DIRS = ("node_modules", ".build", "Pods", ".venv", ".gradle")


def tree_state(root):
    """A digest of everything outside the touched files that can turn a failure into a pass: the
    commit, every tracked change, the untracked files' names and sizes, and when the dependency
    folders last changed (an install). A stored failure is repeated only while this is unchanged."""
    parts = [git(root, "rev-parse", "HEAD") or "", git(root, "diff", "HEAD") or ""]
    for line in (git(root, "ls-files", "--others", "--exclude-standard") or "").splitlines():
        try:
            info = os.stat(os.path.join(root, line))
            parts.append(f"{line} {info.st_size} {info.st_mtime_ns}")
        except OSError:
            continue
    for name in DEPENDENCY_DIRS:
        try:
            parts.append(f"{name} {os.stat(os.path.join(root, name)).st_mtime_ns}")
        except OSError:
            continue
    return sha256_bytes("\n".join(parts).encode("utf-8", "replace"))


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return default


def write_json(path, value):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = f"{path}.{os.getpid()}.tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(value, handle, indent=1)
    os.replace(temporary, path)


def now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


# ---------------------------------------------------------------- the machine lock


def lock_path(checkout):
    return os.path.join(tempfile.gettempdir(), checkout.layout["temp_prefix"] + "heavy.lock")


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def holder(path):
    try:
        marker = os.path.join(path, "pid")
        if os.path.islink(path) or os.path.islink(marker) or not os.path.isfile(marker):
            return None
        with open(marker, encoding="utf-8") as handle:
            pid = int(handle.read(32).strip())
            return pid if 0 < pid < 2**31 else None
    except (OSError, ValueError):
        return None


def remove_lock(path, pid):
    """Remove only an empty abandoned directory or the expected owner's lock marker."""
    try:
        if os.path.islink(path):
            return False
        if pid is not None:
            if os.listdir(path) != ["pid"] or holder(path) != pid:
                return False
            os.unlink(os.path.join(path, "pid"))
        os.rmdir(path)
        return True
    except OSError:
        return False


def take_lock(path, deadline, waiting=None):
    """True once this process holds the lock; False when the deadline passes first. ``waiting`` is
    called once, with the holder's pid, the first time a living holder makes this process wait."""
    while True:
        try:
            os.mkdir(path)
        except FileExistsError:
            pid = holder(path)
            if pid is not None and not alive(pid) and remove_lock(path, pid):
                continue
            if pid is not None and waiting is not None:
                waiting(pid)
                waiting = None
            if pid is None:
                try:
                    if time.time() - os.lstat(path).st_mtime > 30 and remove_lock(path, None):
                        continue
                except FileNotFoundError:
                    pass
            if time.time() >= deadline:
                return False
            time.sleep(0.5)
            continue
        with open(os.path.join(path, "pid"), "w", encoding="utf-8") as handle:
            handle.write(str(os.getpid()))
        return True


def release_lock(path):
    remove_lock(path, os.getpid())


# ---------------------------------------------------------------- one run of the checks


class Result:
    def __init__(self, kind, failed=(), seconds=None, lines=(), log=None, why=""):
        self.kind, self.failed, self.seconds = kind, list(failed), dict(seconds or {})
        self.lines, self.log, self.why = list(lines), log, why


def unjudged(why, words, seconds=None):
    """A run that reached no verdict. It is never a pass and never cached."""
    return Result("not-judged", seconds=seconds, why=why, lines=[f"{HOOK_ID}: NOT JUDGED — {words}"])


def command_for(checkout, flag):
    """The command that judges the files again, as typed from the project's root."""
    script = os.path.join(HERE, "own_checks.py")
    relative = os.path.relpath(script, checkout.root)
    return f"python3 {shlex.quote(script if relative.startswith('..') else relative)} {flag}"


def recovery(checkout, result, flag):
    """What ends a not-judged state: the exact command, then the step that fits the cause."""
    config = checkout.layout.state_file("config.json")
    advice = {
        "timeout": f"The time limit on the tests is own_checks.seconds in {config} ({checkout.seconds} s). "
                   "If the tests need longer, the owner raises it.",
        "turn-limit": "The build took most of that time. The command has no such limit: it stops only the tests, "
                      "and it reuses what is already built.",
        "lock-busy": "Another check on this machine held the lock. Wait for it to end, then run the command.",
        "interrupted": "The run was stopped before it ended. Run the command to finish it.",
        "no-hook": "The checks are not installed in this checkout. Run enforcement/adopt.py from the "
                   "standards repo on this project, then run the command.",
        "no-tests": "Make the test runner include the selected test file, then run the command. When another "
                    "suite owns that test, the owner records it: a dated `tests` entry in "
                    f"{checkout.layout.state_file('rules-exceptions.json')}, or `tests` in own_checks.off in {config}.",
        "unjudged": "Do what the line above names, then run the command.",
        "incomplete": "The run ended early. Run the command and read its whole output.",
    }.get(result.why, "")
    lines = [f"own-checks: nothing was judged, so nothing passed. Judge these files with: {command_for(checkout, flag)}"]
    return lines + ([f"own-checks: {advice}"] if advice else [])


def refuse_unjudged(checkout, result, hook, flag):
    """A required check that reached no verdict refuses what it guards. Exit 2: not judged, not failed."""
    first = result.lines[0].split(" — ", 1)[-1] if result.lines else "the checks reached no verdict"
    lines = [f"FAIL {hook} own-checks:0:not-judged: {first}"] + result.lines[1:] + recovery(checkout, result, flag)
    sys.stderr.write("\n".join(lines) + "\n")
    return 2


def kill_group(process):
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(process.pid, sig)
        except (ProcessLookupError, PermissionError):
            return
        try:
            process.wait(timeout=1)
            return
        except subprocess.TimeoutExpired:
            continue


def failure_lines(checkout, log, failed):
    """The lines a refused push would print for this log; when they name nothing, the output of
    the failing pieces themselves (a linter's own lines rarely carry a FAIL word)."""
    hook = checkout.pre_push()
    found = []
    if hook:
        done = subprocess.run(["sh", hook, "--failures", log, str(MOST_LINES)], capture_output=True, text=True)
        found = [line for line in done.stdout.splitlines() if line.strip() and not line.startswith("gate:")]
    if found:
        return found
    try:
        with open(log, encoding="utf-8", errors="replace") as handle:
            text = handle.read().splitlines()
    except OSError:
        return []
    section, keep = [], False
    for line in text:
        if line.startswith("gate: "):
            keep = any(line.startswith(f"gate: {piece}") for piece in failed) and not line.endswith(" failed")
            continue
        if keep and line.strip() and line != TESTS_START and not GATE_TIME.match(line):
            section.append(line)
    return section[-MOST_LINES:]


def run_checks(checkout, key, files, most=None):
    """pre-push --own on the files, under the lock and the time limit on its tests. ``most`` also limits
    the whole run in seconds, the wait for the lock included."""
    command = checkout.battery()
    if command is None:
        return unjudged("no-hook", "no pre-push hook was found to run the checks")
    os.makedirs(checkout.own_dir, exist_ok=True)
    end = time.time() + most if most else float("inf")
    waiting = min(checkout.seconds, most or checkout.seconds)
    lock = lock_path(checkout)
    try:
        held = take_lock(lock, time.time() + waiting)
    except Interrupted as stopped:
        remove_lock(lock, os.getpid())
        return unjudged("interrupted", f"the run was stopped ({stopped}) while it waited for the machine lock")
    if not held:
        pid = holder(lock)
        return unjudged("lock-busy", f"another run{f' (pid {pid})' if pid else ''} held the machine lock ({lock}) "
                                     f"for the whole {waiting} s")
    try:
        with tempfile.TemporaryDirectory(dir=checkout.own_dir) as scratch:
            listing = os.path.join(scratch, "files")
            with open(listing, "w", encoding="utf-8") as handle:
                handle.writelines(path + "\n" for path in files)
            log = os.path.join(scratch, "output")
            result = check_listing(checkout, command, listing, log, end, most)
            if result.kind != "pass":
                # Keep the diagnostic available at the reported path across a successful retry.
                result.log = os.path.join(checkout.own_dir, f"{key}.log")
                os.replace(log, result.log)
                if result.kind == "not-judged":
                    result.lines.append(f"the whole output is in {result.log}")
            return result
    finally:
        release_lock(lock)


def wait_for(process, log, seconds, end):
    """The battery's exit status; or ``"timeout"`` when its tests ran for ``seconds``, or ``"turn-limit"``
    when the clock reached ``end``. The tests' clock starts at the battery's ``gate-tests-start`` line."""
    tests_end, tail = float("inf"), ""
    with open(log, encoding="utf-8", errors="replace") as output:
        while True:
            try:
                return process.wait(timeout=0.2)
            except subprocess.TimeoutExpired:
                pass
            lines = (tail + output.read()).split("\n")
            tail = lines.pop()
            if TESTS_START in lines:
                tests_end = time.time() + seconds
            if time.time() >= tests_end:
                return "timeout"
            if time.time() >= end:
                return "turn-limit"


def check_listing(checkout, command, listing, log, end, most):
    """Run the selected checks and read their private output before releasing the lock."""
    with open(log, "w", encoding="utf-8") as output:
        process = subprocess.Popen(command + ["--own", listing], cwd=checkout.root, stdin=subprocess.DEVNULL,
                                   stdout=output, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            status = wait_for(process, log, checkout.seconds, end)
        except Interrupted as stopped:
            kill_group(process)
            return unjudged("interrupted", f"the run was stopped ({stopped}) before the checks ended")
        if status in ("timeout", "turn-limit"):
            kill_group(process)
            if status == "timeout":
                return unjudged(status, f"the tests did not finish in {checkout.seconds} s")
            return unjudged(status, f"the checks did not finish in {most} s, the longest a turn's end may take")
    seconds, failed, unmatched, open_pieces = {}, [], False, []
    with open(log, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if line.startswith("gate-no-tests "):
                unmatched = True
            named = GATE_UNJUDGED.match(line)
            if named:
                open_pieces.append(f"{named.group(1)}: {named.group(2)}")
            match = GATE_TIME.match(line)
            if match:
                seconds[match.group(1)] = int(match.group(2))
                if match.group(3) == "failed":
                    failed.append(match.group(1))
    if status < 0 or status in STOPPED_STATUSES:
        return unjudged("interrupted", f"a signal stopped the checks before they ended (status {status})", seconds)
    if status != 0:
        return Result("fail", failed=failed or ["checks"], seconds=seconds, lines=failure_lines(checkout, log, failed))
    # A zero status alone proves nothing: every piece must have reported, and none may be left open.
    if unmatched:
        return unjudged("no-tests", "no selected tests ran. Check exclusions and run the suite that owns them.", seconds)
    if open_pieces:
        return unjudged("unjudged", "; ".join(open_pieces), seconds)
    missing = [piece for piece in PIECES if piece not in seconds]
    if missing:
        return unjudged("incomplete", f"the checks ended without a result for {', '.join(missing)}", seconds)
    return Result("pass", seconds=seconds)


def refusal(result, piece_line, closing):
    """One line per failing piece, then the failure lines, the log's path and the closing line: at most MOST_LINES."""
    lines = [piece_line(piece, result.seconds.get(piece, 0)) for piece in result.failed]
    lines = (lines + result.lines)[:MOST_LINES - 2] + [f"the whole output is in {result.log}"]
    return lines + ([closing] if closing else [])


def record(checkout, session, files, result):
    entry = {"date": now(), "session": session, "files": len(files), "result": result.kind,
             "failed": result.failed, "seconds": result.seconds}
    if result.kind == "not-judged":
        entry["why"] = result.why
    os.makedirs(checkout.shared_dir, exist_ok=True)
    with open(os.path.join(checkout.shared_dir, "own-checks.jsonl"), "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry) + "\n")
    write_json(os.path.join(checkout.own_dir, "last.json"), entry)


class Passes:
    """A short-lived cache for one checkout. A path determines which tests run.

    Stage and commit leave working files unchanged. Keep the pass across both, but expire it
    when another source, test, config or dependency directory changes. Only the checked files
    need a content hash. Metadata for other inputs avoids reading the entire project on a hit.
    """

    def __init__(self, checkout):
        self.path = os.path.join(checkout.own_dir, "passed.json")
        self.context = self.snapshot(checkout)
        saved = read_json(self.path, {})
        self.files = {}
        if self.context and isinstance(saved, dict) and saved.get("context") == self.context:
            if isinstance(saved.get("files"), dict):
                self.files = saved["files"]

    @staticmethod
    def snapshot(checkout):
        paths = git(checkout.root, "ls-files", "--cached", "--others", "--exclude-standard", "-z")
        if paths is None:
            return None
        digest = hashlib.sha256(json.dumps([checkout.platform, checkout.battery()]).encode())
        # TypeScript creates node_modules/.cache itself. Watch package-manager metadata
        # instead of invalidating the first check when its own scratch directory appears.
        inputs = {"node_modules/.package-lock.json", "node_modules/.modules.yaml", "node_modules/.yarn-state.yml",
                  ".build/checkouts", "Pods/Manifest.lock", ".venv/pyvenv.cfg"}
        for path in sorted(set(paths.split("\0")).union(inputs) - {""}):
            try:
                info = os.lstat(os.path.join(checkout.root, path))
            except FileNotFoundError:
                continue
            except OSError:
                return None
            digest.update(json.dumps([path, info.st_mode, info.st_size, info.st_mtime_ns]).encode())
        return digest.hexdigest()

    def includes(self, hashes):
        return all(value and self.files.get(path) == value for path, value in hashes.items())

    def remember(self, hashes):
        if self.context:
            self.files.update(hashes)
            write_json(self.path, {"context": self.context, "files": self.files})


# ---------------------------------------------------------------- the entries


def read_event():
    raw = sys.stdin.read()
    try:
        event = json.loads(raw) if raw.strip() else {}
    except ValueError:
        event = {}
    return event if isinstance(event, dict) else {}


def checkout_of(event):
    root = repo_root(event.get("cwd") or os.getcwd())
    return Checkout(root) if root else None


def owner_root(path):
    """The root of the checkout a path belongs to: the nearest existing folder's git top level."""
    folder = os.path.dirname(path)
    while folder and not os.path.isdir(folder):
        folder = os.path.dirname(folder)
    return repo_root(folder)


def in_this_checkout(checkout, relative):
    """True when the path belongs to this checkout and not to another git worktree nested in it."""
    owner = owner_root(os.path.join(checkout.root, relative))
    return not owner or os.path.realpath(owner) == os.path.realpath(checkout.root)


def nested_checkouts(checkout):
    """The repository's other worktrees that sit inside this checkout's folder (agents' worktrees)."""
    listing = git(checkout.root, "worktree", "list", "--porcelain") or ""
    mine = os.path.realpath(checkout.root)
    found = []
    for line in listing.splitlines():
        if line.startswith("worktree "):
            path = os.path.realpath(line[len("worktree "):])
            if path != mine and path.startswith(mine + os.sep) and os.path.isdir(path):
                found.append(Checkout(path))
    return found


def touched(event):
    checkout = checkout_of(event)
    tool_input = event.get("tool_input") or {}
    path = tool_input.get("file_path") or tool_input.get("notebook_path")
    if not checkout or not path:
        return 0
    if not os.path.isabs(path):
        path = os.path.join(event.get("cwd") or checkout.root, path)
    relative = os.path.relpath(os.path.realpath(path), os.path.realpath(checkout.root)).replace(os.sep, "/")
    if relative == ".." or relative.startswith("../"):
        return 0
    owner = owner_root(os.path.realpath(path))
    if owner and os.path.realpath(owner) != os.path.realpath(checkout.root):
        # A file in a worktree nested in this checkout (an agent's) is recorded, and checked, in that worktree.
        checkout = Checkout(owner)
        relative = os.path.relpath(os.path.realpath(path), os.path.realpath(owner)).replace(os.sep, "/")
    os.makedirs(checkout.own_dir, exist_ok=True)
    listing = os.path.join(checkout.own_dir, session_key(event) + ".touched")
    try:
        with open(listing, encoding="utf-8") as handle:
            if relative in handle.read().splitlines():
                return 0
    except OSError:
        pass
    with open(listing, "a", encoding="utf-8") as handle:
        handle.write(relative + "\n")
    return 0


def touched_by(checkout, event):
    """The paths this session touched — on SubagentStop only this agent's, on Stop the session's and its agents'."""
    session = safe_name(event.get("session_id") or "session")
    if event.get("hook_event_name") == "SubagentStop" and event.get("agent_id"):
        names = [session_key(event) + ".touched"]
    else:
        try:
            names = sorted(name for name in os.listdir(checkout.own_dir)
                           if name == session + ".touched" or (name.startswith(session + ".") and name.endswith(".touched")))
        except OSError:
            names = []
    paths = []
    for name in names:
        try:
            with open(os.path.join(checkout.own_dir, name), encoding="utf-8") as handle:
                paths += [line.strip() for line in handle if line.strip()]
        except OSError:
            continue
    return [path for path in paths if in_this_checkout(checkout, path)]


def stop(event):
    """Checks this session's files in this checkout and in every worktree nested in it."""
    checkout = checkout_of(event)
    if not checkout:
        return 0
    codes = [stop_in(each, event) for each in [checkout] + nested_checkouts(checkout)]
    return 2 if 2 in codes else 0


def stop_in(checkout, event):
    files = [p for p in checkout.code_paths(touched_by(checkout, event)) if os.path.isfile(os.path.join(checkout.root, p))]
    if not files:
        return 0
    key = session_key(event)
    hashes = {path: file_hash(checkout.root, path) for path in files}
    passes = Passes(checkout)
    if event.get("hook_event_name") != "SubagentStop":
        # The files a subagent's own finish-time check already passed, unchanged since, are proven.
        hashes = {path: digest for path, digest in hashes.items() if passes.files.get(path) != digest}
        files = list(hashes)
        if not files:
            record(checkout, key, [], Result("cached-pass"))
            return 0
    print_now = fingerprint(hashes)
    tree_now = tree_state(checkout.root)
    state_file = os.path.join(checkout.own_dir, key + ".state.json")
    state = read_json(state_file, {})
    if passes.context and state.get("passed") == print_now and state.get("passed_context") == passes.context:
        record(checkout, key, files, Result("cached-pass"))
        return 0
    if state.get("failed") == print_now and state.get("failed_tree") == tree_now:
        record(checkout, key, files, Result("cached-fail", failed=state.get("failed_pieces", [])))
        lines = state.get("failed_lines") or [CLOSING]
        sys.stderr.write(f"{HOOK_ID}: the same files as the last check, unchanged, so it was not run again:\n"
                         + "\n".join(lines) + "\n")
        return 2
    result = run_checks(checkout, key, files, most=STOP_SECONDS)
    record(checkout, key, files, result)
    if result.kind == "pass":
        state.update(passed=print_now, passed_context=passes.context)
        write_json(state_file, state)
        passes.remember(hashes)
        print(f"{HOOK_ID}: configured checks passed on {len(files)} changed file(s)")
        return 0
    if result.kind == "not-judged":
        # The session stays usable. The commit of these files is what refuses until they are judged.
        print("\n".join(result.lines + recovery(checkout, result, "--worktree")
                        + ["own-checks: a commit of these files is refused until they are judged."]))
        return 0
    lines = refusal(result, lambda piece, secs: f"{HOOK_ID}: {piece} failed ({secs} s)", CLOSING)
    state.update(failed=print_now, failed_tree=tree_now, failed_lines=lines, failed_pieces=result.failed)
    write_json(state_file, state)
    sys.stderr.write("\n".join(lines) + "\n")
    return 2


def blob_hash(root, tip, path):
    done = subprocess.run(["git", "cat-file", "blob", f"{tip}:{path}"], cwd=root, capture_output=True)
    return sha256_bytes(done.stdout) if done.returncode == 0 else None


def range_seat(base, tip):
    root = repo_root(os.getcwd())
    if not root:
        print("own-checks: not inside a git repository; nothing to check")
        return 0
    checkout = Checkout(root)
    changed = git(root, "diff", "--name-only", "--diff-filter=d", base, tip)
    if changed is None:
        print(f"FAIL pre-push {base}..{tip}:0:own-checks: the range could not be read", file=sys.stderr)
        return 1
    files = checkout.code_paths([line for line in changed.splitlines() if line])
    at_tip = {path: blob_hash(root, tip, path) for path in files}
    files = [path for path in files if at_tip[path]]
    if not files:
        print("own-checks: no code file changed in this range")
        return 0
    passes = Passes(checkout)
    if passes.includes(at_tip):
        record(checkout, "push", files, Result("cached-pass"))
        print(f"own-checks: already proven at finish time ({len(files)} file(s))")
        return 0
    present = [path for path in files if os.path.isfile(os.path.join(root, path))]
    differ = [path for path in files if path not in present or file_hash(root, path) != at_tip[path]]
    if differ:
        # The checks read the working tree; a file that differs from the pushed commit would judge
        # content that is not being pushed.
        for path in differ:
            print(f"FAIL own-checks {path}:0:working-tree: this file differs from the commit being pushed; "
                  f"commit the change or set it aside, then push again", file=sys.stderr)
        return 1
    result = run_checks(checkout, "push", present)
    record(checkout, "push", present, result)
    if result.kind == "pass":
        passes.remember(at_tip)
        print(f"own-checks: configured checks passed on {len(present)} file(s)")
        return 0
    if result.kind == "not-judged":
        return refuse_unjudged(checkout, result, "pre-push", f"--range {base} {tip}")
    lines = refusal(result, lambda piece, secs: f"FAIL own-checks {tip}:0:{piece}: the {piece} piece failed on what "
                    f"this push changed ({secs} s)", "")
    sys.stderr.write("\n".join(lines) + "\n")
    return 1


def worktree():
    """Use the existing finish-time battery from any editor, without staging or committing."""
    root = repo_root(os.getcwd())
    if not root:
        print("own-checks: run inside a Git checkout", file=sys.stderr)
        return 1
    checkout = Checkout(root)
    changed = git(root, "diff", "HEAD", "--name-only", "--diff-filter=d", "-z")
    added = git(root, "ls-files", "--others", "--exclude-standard", "-z")
    if not checkout.platform or changed is None or added is None:
        print("own-checks: cannot determine the platform or changes against HEAD", file=sys.stderr)
        return 1
    files = checkout.code_paths([path for path in (changed + added).split("\0") if path])
    if not files:
        print("own-checks: no changed code files in this checkout")
        return 0
    if any("\n" in path or not os.path.isfile(os.path.join(root, path)) for path in files):
        print("own-checks: cannot read every changed path as one file per line", file=sys.stderr)
        return 1
    hashes = {path: file_hash(root, path) for path in files}
    passes = Passes(checkout)
    if passes.includes(hashes):
        print(f"own-checks: already verified ({len(files)} file(s))")
        record(checkout, "worktree", files, Result("cached-pass"))
        return 0
    result = run_checks(checkout, "worktree", files)
    record(checkout, "worktree", files, result)
    if result.kind == "pass":
        passes.remember(hashes)
        print(f"own-checks: configured checks passed on {len(files)} changed file(s)")
        return 0
    if result.kind == "not-judged":
        print("\n".join(result.lines + recovery(checkout, result, "--worktree")), file=sys.stderr)
        return 2
    lines = refusal(result, lambda piece, secs: f"own-checks: {piece} failed ({secs} s)", "")
    print("\n".join(lines), file=sys.stderr)
    return 1


def staged():
    """The finish-time check at commit: the staged code files, in the working tree. Runs wherever
    the session was opened, because git runs it, not Claude Code. Content a finish-time check
    already passed is not checked again."""
    root = repo_root(os.getcwd())
    if not root:
        return 0
    checkout = Checkout(root)
    listed = git(root, "diff", "--cached", "--name-only", "--diff-filter=d")
    if listed is None:
        print("FAIL pre-commit index:0:own-checks: the staged files could not be read", file=sys.stderr)
        return 1
    files = checkout.code_paths([line for line in listed.splitlines() if line])
    if not files:
        print("own-checks: no code file staged")
        return 0
    staged_hash = {}
    for path in files:
        done = subprocess.run(["git", "cat-file", "blob", f":{path}"], cwd=root, capture_output=True)
        staged_hash[path] = sha256_bytes(done.stdout) if done.returncode == 0 else None
    passes = Passes(checkout)
    if passes.includes(staged_hash):
        record(checkout, "commit", files, Result("cached-pass"))
        print(f"own-checks: already proven at finish time ({len(files)} file(s))")
        return 0
    differ = [path for path in files if not os.path.isfile(os.path.join(root, path))
              or file_hash(root, path) != staged_hash[path]]
    if differ:
        # The checks read the working tree; a partly staged file would judge what is not committed.
        for path in differ:
            print(f"FAIL pre-commit {path}:0:own-checks: this file has changes that are not staged; stage them "
                  f"or set them aside, then commit again", file=sys.stderr)
        return 1
    result = run_checks(checkout, "commit", files)
    record(checkout, "commit", files, result)
    if result.kind == "pass":
        passes.remember(staged_hash)
        print(f"own-checks: configured checks passed on {len(files)} staged file(s)")
        return 0
    if result.kind == "not-judged":
        return refuse_unjudged(checkout, result, "pre-commit", "--staged")
    lines = refusal(result, lambda piece, secs: f"FAIL pre-commit own-checks:0:{piece}: the {piece} piece failed on "
                    f"the staged files ({secs} s)", "")
    sys.stderr.write("\n".join(lines) + "\n")
    return 1


def status():
    root = repo_root(os.getcwd())
    if not root:
        print("own-checks: not inside a git repository")
        return 0
    last = read_json(os.path.join(Checkout(root).own_dir, "last.json"), None)
    if not last:
        print("own-checks: no finish-time check has run in this checkout")
        return 0
    print(f"own-checks: {last.get('result')} on {last.get('files')} file(s) at {last.get('date')} (session {last.get('session')})")
    if last.get("result") == "not-judged":
        print(f"not judged: {last.get('why') or 'no reason recorded'}. Nothing passed. Judge the changed files with: "
              f"{command_for(Checkout(root), '--worktree')}")
    seconds = ", ".join(f"{piece} {secs} s" for piece, secs in (last.get("seconds") or {}).items()) or "none"
    print(f"failed: {', '.join(last.get('failed') or []) or 'none'}; seconds: {seconds}")
    return 0


USAGE = "usage: own_checks.py --stop | --touched | --range <base> <tip> | --staged | --worktree | --status"


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    catch_signals()
    try:
        return entry(argv)
    except Interrupted as stopped:
        # Outside a run of the battery nothing is held: say so and end. --stop keeps the session usable.
        print(f"own-checks: NOT JUDGED — stopped by {stopped} before the checks ran", file=sys.stderr)
        return 0 if argv == ["--stop"] else 2


def entry(argv):
    if argv == ["--stop"]:
        return stop(read_event())
    if argv == ["--touched"]:
        return touched(read_event())
    if len(argv) == 3 and argv[0] == "--range":
        return range_seat(argv[1], argv[2])
    if argv == ["--worktree"]:
        return worktree()
    if argv == ["--staged"]:
        return staged()
    if argv == ["--status"]:
        return status()
    print(USAGE, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
