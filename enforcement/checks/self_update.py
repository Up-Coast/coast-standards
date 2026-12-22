#!/usr/bin/env python3
"""Keep a project on the newest release of the standards — run at the start of every agent
session (the session hook ``rules-at-start`` calls ``update`` before it prints the rules) and by
hand: ``python3 <checks_dir>/self_update.py``.

When the project's config has ``auto_update`` true (the default) and a newer release than the
one in ``<state_dir>/standards-version`` exists:

1. If the remote's default branch already carries that release, nothing is installed here: the
   session is told to merge it, because the session that put it there also applied its new rules
   (two sessions must not pay for the same fix).
2. A release with a higher major version than the project's is never installed here: the session
   is told the major exists and follows the release the project carries. A major is adopted on
   purpose, per project, by running the installer with ``--release``.
3. On a clean branch the release is fetched (releases.py), its own adopt.py installs it with ``--yes``,
   and the files it wrote are committed on their own, as one commit on the current branch. Nothing
   is pushed: the push gate runs when the session pushes.
4. The session is told what changed (the changelog sections between the two releases) and what
   the new or changed checks find in the existing code (findings, files, areas), with the rule
   that sizes the fix: a 3 or less in story points is fixed in this session; a 5 or more waits
   for the builder's yes.

It never stops a session: a failure is one line saying which release the session follows.
Stdlib only; shipped into the project's checks directory.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys

# The project's tree must stay clean: no __pycache__ beside the checks, from this process or its children.
sys.dont_write_bytecode = True
CHILD_ENV = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, "PYTHONDONTWRITEBYTECODE": "1"}

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import config as config_table  # noqa: E402
import layout as layout_table  # noqa: E402
import releases  # noqa: E402

ADOPT_TIMEOUT_SECONDS = 240
SCAN_TIMEOUT_SECONDS = 120
SIGNATURES_FILE = "rules_signatures.json"
# The sizing rule, said to the session with every update that brings new or changed rules.
SIZING = ("Apply the new and changed rules to the existing code. Size that work in story points first: "
          "a 3 or less (one module or feature, a handful of files, a mechanical change, the existing tests "
          "show nothing broke) is done in this session, in its own commit, before other work. A 5 or more "
          "(many files, more than one module or feature, real unknowns, or regression testing beyond the "
          "existing tests) is not started: ask the builder in one line, with the size and why, and wait for a yes.")


# A major version changes what an adopted project must do, so no session crosses one on its own.
MAJOR_HELD = ("Coast Engineering Standards {newest} is a new major version (this project carries {installed}). A major version is "
              "never installed automatically: this session follows {installed}. To adopt it on purpose, read its "
              "changelog, then run the installer with --release {newest}.")


def git(root, *args, timeout=60, strip=True):
    try:
        done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, env=CHILD_ENV, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode != 0:
        return None
    return done.stdout.strip() if strip else done.stdout


def read(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read().strip()
    except OSError:
        return ""


def dirty_paths(root):
    """Every path git reports as changed or untracked, relative to the root."""
    listing = git(root, "status", "--porcelain", "--untracked-files=all", "-z", strip=False)  # the status columns lead with a space
    if listing is None:
        raise RuntimeError("could not inspect local changes")
    paths, entries = set(), listing.split("\0")
    index = 0
    while index < len(entries):
        entry = entries[index]
        index += 1
        if len(entry) < 4:
            continue
        paths.add(entry[3:])
        if entry[0] in "RC":   # a rename carries its old path as the next entry
            index += 1
    return paths


def checkout(root):
    """Identify the current branch and commit, including a switch to another branch at the same commit."""
    return git(root, "symbolic-ref", "-q", "HEAD"), git(root, "rev-parse", "--verify", "HEAD")


def matches_install(root, paths, expected):
    """Verify the changed files still match the installer's writes before staging any of them."""
    if not isinstance(expected, dict) or not paths.issubset(expected):
        return False
    for relative in paths:
        path = os.path.join(root, relative)
        if expected[relative] is None:
            if os.path.lexists(path):
                return False
        elif os.path.islink(path) or not os.path.isfile(path):
            return False
        else:
            with open(path, "rb") as handle:
                if hashlib.sha256(handle.read()).hexdigest() != expected[relative]:
                    return False
    return True


def signature_rows(path):
    try:
        with open(path, encoding="utf-8") as handle:
            document = json.load(handle)
    except (OSError, ValueError):
        return {}
    return {row["id"]: row for row in document.get("signatures", []) if isinstance(row, dict) and row.get("id")}


def remote_version(root, state_file):
    """The release the remote's default branch carries, or None when it cannot be read."""
    head = git(root, "symbolic-ref", "--short", "refs/remotes/origin/HEAD") or "origin/main"
    branch = head.split("/", 1)[1] if "/" in head else head
    if git(root, "fetch", "--quiet", "origin", branch, timeout=45) is None:
        return None, head
    return git(root, "show", f"{head}:{state_file}"), head


def findings_of(root, checks, platform, ids):
    """(findings, files, areas) the scanner reports on the whole tree for ``ids``."""
    try:
        done = subprocess.run([sys.executable, os.path.join(checks, "check_rules.py"), "--tree", "--only", ",".join(sorted(ids)),
                               "--platform", platform], cwd=root, capture_output=True, text=True, env=CHILD_ENV,
                              timeout=SCAN_TIMEOUT_SECONDS)
    except (OSError, subprocess.TimeoutExpired):
        return None
    files = []
    for line in done.stdout.splitlines():
        parts = line.split(" ", 2)
        if len(parts) == 3 and parts[0] == "FAIL" and parts[1] != "ratchet":
            files.append(parts[2].split(":", 1)[0])
    areas = sorted({"/".join(path.split("/")[:2]) if "/" in path else "." for path in files})
    return len(files), len(set(files)), areas


def update(root):
    """The lines the session is told. Never raises; never stops the session."""
    try:
        return _update(root)
    except Exception as error:  # noqa: BLE001 — a self-update must never stop a session
        return [f"Coast Engineering Standards self-update did not run ({type(error).__name__}: {error}); "
                "this session follows the release the project carries."]


def _update(root):
    layout = layout_table.load(root)
    try:
        table = config_table.load(root)
    except config_table.ConfigError as error:
        return [f"Coast Engineering Standards self-update skipped: {error}"]
    version_file = layout.state_file("standards-version")
    installed = read(os.path.join(root, version_file)) or "unknown"
    if not table.get("auto_update", True):
        return [f"Coast Engineering Standards auto_update is off (config): this session follows {installed}."]
    try:
        newest = releases.newest_version()
    except releases.ReleaseError as error:
        return [f"Coast Engineering Standards could not check for a newer release ({error}); this session follows {installed}."]
    if not releases.is_newer(newest, installed):
        return []
    remote, head = remote_version(root, version_file)
    if remote and not releases.is_newer(newest, remote):
        return [f"Coast Engineering Standards {newest} is already on {head} (this checkout carries {installed}). "
                f"Use the project's approved process to bring in {head} when authorized. "
                "Keep pinned review branches at their agreed revision. Do not re-apply the new rules here."]
    newest_major, installed_major = releases.parse(newest), releases.parse(installed)
    if newest_major and installed_major and newest_major[0] > installed_major[0]:
        return [MAJOR_HELD.format(newest=newest, installed=installed)]
    checks = os.path.join(root, layout["checks_dir"])
    before_rows = signature_rows(os.path.join(checks, SIGNATURES_FILE))
    start = checkout(root)
    if not all(start):
        return [f"Coast Engineering Standards update deferred on a detached or uncommitted checkout. Following {installed}."]
    deferred = f"Coast Engineering Standards update deferred due to local changes. Following {installed}."
    if dirty_paths(root):
        return [deferred]
    try:
        release_dir = releases.fetch_release(newest)
    except releases.ReleaseError as error:
        return [f"Coast Engineering Standards {newest} is out but could not be fetched ({error}); this session follows {installed}."]
    if checkout(root) != start or dirty_paths(root):
        return [deferred]
    try:
        done = subprocess.run([sys.executable, os.path.join(release_dir, "enforcement", "adopt.py"), root, "--yes",
                               "--report-changes"],
                              cwd=root, capture_output=True, text=True, timeout=ADOPT_TIMEOUT_SECONDS,
                              env=CHILD_ENV)
    except subprocess.TimeoutExpired:
        return [f"Coast Engineering Standards {newest}: the install took over {ADOPT_TIMEOUT_SECONDS}s and was stopped; "
                f"run python3 {os.path.join(release_dir, 'enforcement', 'adopt.py')} {root} --yes and commit what it writes."]
    if done.returncode != 0:
        tail = " / ".join((done.stdout + done.stderr).strip().splitlines()[-3:])
        return [f"Coast Engineering Standards {newest}: the install failed ({tail}); this session follows {installed}."]
    lines = [f"Coast Engineering Standards updated itself: {installed} → {newest}."]
    changed = dirty_paths(root)
    try:
        expected = json.loads(done.stdout.splitlines()[-1])
    except (ValueError, IndexError):
        expected = None
    if (checkout(root) != start or git(root, "diff", "--cached", "--quiet") is None
            or not matches_install(root, changed, expected)):
        return [f"Coast Engineering Standards {newest}: checkout or file changes during installation. "
                "Review the working tree before continuing. Nothing staged by the updater, nothing committed."]
    if changed:
        written = sorted(changed)
        message = f"Coast Engineering Standards {installed.split('+', 1)[0]} → {newest} (self-update)"
        staged = git(root, "--literal-pathspecs", "add", "-A", "--", *written)
        committed = (staged is not None and checkout(root) == start and matches_install(root, changed, expected)
                     and git(root, "--literal-pathspecs", "commit", "-q", "-m", message, "--", *written, timeout=180) is not None)
        if committed:
            lines.append(f"Committed on its own as \"{message}\" ({git(root, 'rev-parse', '--short', 'HEAD')}); "
                         "it goes out with this session's next push.")
        else:
            lines.append("The update's files could not be committed on their own; commit them before other work: "
                         + ", ".join(written))
    notes = releases.changelog_between(release_dir, installed, newest)
    if notes:
        lines += ["What changed (CHANGELOG.md):", notes]
    after_rows = signature_rows(os.path.join(checks, SIGNATURES_FILE))
    new_or_changed = {sid for sid, row in after_rows.items() if before_rows.get(sid) != row}
    platform = read(os.path.join(root, layout.state_file("platform")))
    if new_or_changed and platform:
        found = findings_of(root, checks, platform, new_or_changed)
        if found is None:
            lines.append(f"New or changed checks: {', '.join(sorted(new_or_changed))} — the tree scan did not finish; "
                         f"run python3 {layout['checks_dir']}/check_rules.py --tree --only <ids> to size the work.")
        else:
            count, files, areas = found
            lines.append(f"New or changed checks: {', '.join(sorted(new_or_changed))}. In the existing code they find "
                         f"{count} finding(s) in {files} file(s)" + (f", across {len(areas)} area(s): {', '.join(areas)}." if areas else "."))
    lines.append("Rules written only as text (review rules) cannot be counted: read the changelog above for them.")
    lines.append(SIZING)
    return lines


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    start = argv[0] if argv else os.getcwd()
    root = git(start, "rev-parse", "--show-toplevel") or start
    lines = update(root)
    print("\n".join(lines) if lines else "Coast Engineering Standards: this project carries the newest release.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
