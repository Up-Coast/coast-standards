#!/usr/bin/env python3
"""A red default branch, and the nightly deploy.

    nightly.py check  [--runner TEXT]   the job after a merge: full_check run --kind main-check; exit 1 when red
    nightly.py fix    [--runner TEXT]   the default branch is red on record: hand it to the agent, check again,
                                        tell the builder when it stays red
    nightly.py deploy [--runner TEXT]   the nightly run: pull, check, fix when red, deploy when green; a deploy
                                        that fails goes to the agent and is run again
    nightly.py schedule --print launchd|cron|systemd
                                        what runs ``nightly.py deploy`` at deploy.time; it only prints
    nightly.py red [--pending]          one line when the newest record for the remote's default branch
                                        is red, nothing when green (the line a session starts with);
                                        with --pending also one line when full checks are pending on it
    nightly.py verify [--runner TEXT]   the check before a deploy, started by hand on this machine: no
                                        scheduler, no hosted runner. The clean checkout must be the remote
                                        default branch's exact commit; the checks the records do not
                                        already prove for it run (full_check run); the commit is confirmed
                                        unchanged; then VERIFIED <sha> is printed. It never pulls and never
                                        deploys. Exit 0 verified, 1 a check failed, 2 nothing could be judged.
    nightly.py pending                  the pending line alone: nothing when the default branch's commit has
                                        a passing full run on record

The pending line appears when ``full_checks.where`` is ``after-merge`` and no passing run on record is
for the default branch's exact commit. It states what is on record and the command; nothing in this file
promises that a runner or a schedule will check the commit.

The settings come from the project's config: ``deploy.command``, ``deploy.nightly``, ``deploy.time``,
``fixer.command`` (the agent; its last argument is the prompt), ``fixer.attempts``,
``notify.command`` (run with one line as its last argument; blank prints the line) and
``runs.branch``. The agent is told to fix the cause on the default branch, never weaken a test,
run only the failed tests and the tests related to what it changes, commit and push, and not deploy.
When the deploy command itself fails, the agent is told to find the cause and fix it, wherever it is, and
the nightly run then runs the deploy again, up to ``fixer.attempts`` times.

Stdlib only; shipped into the project's checks directory with the other checks.
"""

from __future__ import annotations

import argparse
import os
import re
import shlex
import subprocess
import sys
from xml.sax.saxutils import escape

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import full_check  # noqa: E402
import layout as layout_table  # noqa: E402
import runs  # noqa: E402

CHECKED_KINDS = ("main-check", "nightly-deploy")
FIX_LOG = "last-fix.log"
DEPLOY_LOG = "last-deploy.log"
NIGHTLY_LOG = "nightly.log"
FAILURE_LINES = 40
LANDING_RULES = ("Land the fix on the default branch the way this project lands work: push it, or, when the branch "
                 "is protected and refuses the push, open a pull request and merge it yourself once its checks pass.")
FIX_RULES = ("Fix the cause on the default branch. Never weaken, skip or delete a test to make it pass. "
             "Run only the tests that failed and the tests related to what you change, never the whole suite. "
             f"{LANDING_RULES} Do not deploy.")
DEPLOY_FIX_RULES = ("Find out why the deploy failed and fix the cause, wherever it is, so the deploy can finish: in the "
                    "project's code, or in what the deploy depends on (a tool missing on this machine, a lock that is "
                    "still held, a service that was briefly down). Never weaken, skip or delete a test, never delete "
                    "data and never skip a database change to get past it. When the fix is a change to the project, "
                    "run only the tests related to what you change. "
                    f"{LANDING_RULES} When the cause has already passed and nothing needs changing, change nothing "
                    "and say so. Do not run the deploy command yourself: the nightly run runs it again when you finish.")
# What `schedule --print launchd` fills; the example template in enforcement/ci carries these names.
PLACEHOLDERS = {"label": "__LABEL__", "python": "__PYTHON__", "nightly": "__NIGHTLY_PY__", "root": "__PROJECT_FOLDER__",
                "hour": "__HOUR__", "minute": "__MINUTE__", "log": "__LOG_FILE__", "path": "__PATH__"}


# ---------------------------------------------------------------- the pieces

def notify(table, line):
    """Tell the builder one line through ``notify.command``; a blank command prints it."""
    command = ((table.get("notify") or {}).get("command") or "").strip()
    print(line)
    if not command:
        return
    try:
        subprocess.run(shlex.split(command) + [line], capture_output=True, text=True, timeout=120, env=runs.child_env())
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        print(f"nightly: the notify command did not run ({error})", file=sys.stderr)


def not_ready(root, remote, expected=None):
    """Why the checkout cannot be checked or deployed, or None: it must be on the default branch and clean."""
    branch = runs.default_branch(root, remote)
    current = runs.git_out(root, "symbolic-ref", "-q", "--short", "HEAD")
    if current != branch:
        return f"the checkout is on {current or 'a detached HEAD'}, not {branch}"
    return full_check.checkout_problem(root, expected)


def pull(root, remote):
    """Fast-forward to the remote's default branch; the reason when it could not, else None."""
    if not remote:
        return None
    status, _, err = runs.git(root, "pull", "--ff-only", "--quiet", remote, runs.default_branch(root, remote), timeout=180)
    if status:
        return f"git pull --ff-only failed ({err.strip().splitlines()[-1] if err.strip() else 'no reason given'})"
    # A fast-forward pull also succeeds when the local branch is ahead of the remote.
    fetched = runs.git_out(root, "rev-parse", "--verify", "FETCH_HEAD")
    if not fetched or runs.head_sha(root) != fetched:
        return "the checkout does not match the remote's default branch"
    return None


def release_problem(root, remote, expected):
    """Recheck the candidate immediately before invoking the release command."""
    if remote:
        ref = "refs/heads/" + runs.default_branch(root, remote)
        status, out, _ = runs.git(root, "ls-remote", "--exit-code", remote, ref, timeout=30)
        if status or out.split() != [expected, ref]:
            return "cannot confirm the verified commit at the remote default branch"
    return not_ready(root, remote, expected or "")


def newest_for(all_records, sha, kinds=CHECKED_KINDS):
    for record in all_records:
        if record.get("sha") == sha and record.get("kind") in kinds:
            return record
    return None


def fix_prompt(record, root):
    """The prompt the agent gets: what failed, the failure lines, the rules."""
    lines = [f"The default branch is red at {full_check.short(record.get('sha'))}. Failed checks: "
             f"{', '.join(record.get('failed') or [])}."]
    if record.get("failed_tests"):
        lines.append("Failed test files: " + " ".join(record["failed_tests"]))
    try:
        with open(os.path.join(runs.git_dir(root), runs.GATE_DIR, full_check.LOG_NAME), encoding="utf-8") as handle:
            failures = full_check.failure_lines(handle.read().splitlines(), FAILURE_LINES)
    except OSError:
        failures = []
    if failures:
        lines += ["Failure lines:", *failures]
    lines.append(FIX_RULES)
    return "\n".join(lines)


def deploy_fix_prompt(root, command, status):
    """The prompt the agent gets when the deploy command failed: the command, how it ended, the end of its
    output, the rules."""
    lines = [f"The checks passed at {full_check.short(runs.head_sha(root))}, and then the deploy command failed: "
             f"`{command}` exited {status}."]
    try:
        with open(os.path.join(runs.git_dir(root), runs.GATE_DIR, DEPLOY_LOG), encoding="utf-8") as handle:
            output = [line for line in handle.read().splitlines() if line.strip()][-FAILURE_LINES:]
    except OSError:
        output = []
    if output:
        lines += ["The end of its output:", *output]
    lines.append(DEPLOY_FIX_RULES)
    return "\n".join(lines)


def fix_loop(root, table, red, runner):
    """Hand a red record to the agent until it is green or the attempts run out. Every check but the
    last is recorded here; the last is returned unrecorded (``pending``) for the caller to record."""
    fixer = table.get("fixer") or {}
    command = (fixer.get("command") or "").strip()
    limit = int(fixer.get("attempts", 2))
    remote = runs.remote_name(root)
    attempts = int(red.get("fix_attempts") or 0)
    last, pending = red, None
    while not runs.passed(last) and attempts < limit and command:
        if pending:
            runs.record(root, pending)
        attempts += 1
        print(f"nightly: fix attempt {attempts} of {limit}: {command}")
        full_check.stream(root, shlex.split(command) + [fix_prompt(last, root)], FIX_LOG)
        reason = not_ready(root, remote) or pull(root, remote)
        if reason:
            print(f"nightly: the fixer's commit is not on the remote's default branch or cannot be checked ({reason})")
            last = pending = dict(last, fix_attempts=attempts, note=reason)
            break
        candidate = runs.head_sha(root)
        status, checked = full_check.run(root, kind=last.get("kind") or "main-check", runner=runner, record=False,
                                         extra={"fix_attempts": attempts})
        if checked is None:
            if status != 0:
                last = pending = dict(last, fix_attempts=attempts, note="verification could not run")
                break
            checked = {"kind": last.get("kind") or "main-check", "sha": candidate, "runner": runner or "local",
                       "failed": [], "fix_attempts": attempts, "note": "passed on another record"}
        last = pending = checked
    return last, pending, attempts


def verify_command(root):
    """The command that verifies the default branch's commit on this machine, as typed from the project's root."""
    return f"python3 {shlex.quote(layout_table.load(root).value('checks_dir') + '/nightly.py')} verify"


def default_tip(root, remote):
    """The remote default branch's commit as this checkout last saw it, else HEAD."""
    tip = None
    if remote:
        tip = runs.git_out(root, "rev-parse", "--verify", "-q", f"refs/remotes/{remote}/{runs.default_branch(root, remote)}")
    return tip or runs.head_sha(root)


def pending_line(root, all_records, tip, table):
    """One line when the whole set of checks is left to a later run and no passing run on record is
    for ``tip`` itself; else None. A red record is the red line's to report."""
    if ((table.get("full_checks") or {}).get("where") or "push") != "after-merge" or not tip:
        return None
    record = full_check.verified_prior(root, all_records, tip)
    if record is not None and not runs.passed(record):
        return None
    if record is not None and record.get("sha") == tip:
        return None
    if record is None:
        standing = "no full run is on record for it or for any commit before it"
    else:
        count = runs.git_out(root, "rev-list", "--count", f"{record['sha']}..{tip}") or "?"
        standing = f"{count} commit(s) since the last full run that passed ({full_check.describe(record)})"
    return (f"Full checks are PENDING on the default branch at {full_check.short(tip)}: {standing}. Nothing on record "
            f"says a runner will check it. Before a deploy, run on a clean checkout of it: {verify_command(root)}")


def verify(root, runner):
    """The check before a deploy, by hand. Only VERIFIED (exit 0) authorizes a deploy of the printed commit."""
    table = runs.load_config(root)
    remote = runs.remote_name(root)
    branch = runs.default_branch(root, remote)
    again = f"Then run again: {verify_command(root)}"
    reason = not_ready(root, remote)
    if reason:
        print(f"FAIL verify HEAD:0:not-ready: {reason}. Check out {branch} with nothing uncommitted and nothing "
              f"untracked. {again}", file=sys.stderr)
        return 2
    head = runs.head_sha(root)
    reason = release_problem(root, remote, head)
    if reason:
        print(f"FAIL verify {full_check.short(head)}:0:not-the-remote-commit: {reason}. This checkout must be the "
              f"exact commit at {remote}/{branch}: run `git pull --ff-only {remote} {branch}`, or push what the "
              f"remote does not have. {again}", file=sys.stderr)
        return 2
    if not remote:
        print(f"verify: this repository has no remote; the local {branch} is the candidate")
    status, checked = full_check.run(root, kind="local", runner=runner or "local")
    if status != 0 and checked is None:
        print(f"verify: NOT VERIFIED. The checks could not run on {full_check.short(head)}; the line above says why. "
              f"Do not deploy. {again}", file=sys.stderr)
        return 2
    if status != 0:
        print(f"verify: NOT VERIFIED. {full_check.describe(checked)}. Do not deploy. Fix the cause and land it on "
              f"{branch}. The next run repeats what failed and checks what changed. {again}", file=sys.stderr)
        return 1
    reason = release_problem(root, remote, head)
    if reason:
        print(f"FAIL verify {full_check.short(head)}:0:moved: {reason}. The candidate changed while it was checked, "
              f"so nothing is verified. Do not deploy. {again}", file=sys.stderr)
        return 2
    command = ((table.get("deploy") or {}).get("command") or "").strip()
    print(f"verify: VERIFIED {head} on {branch}. Every check passed on this exact commit and it did not move. "
          "Deploy this commit and no other." + (f" The deploy command on record: {command}" if command else ""))
    return 0


def record_pending(root, pending, **fields):
    if pending is not None:
        _, note = runs.record(root, dict(pending, **fields))
        print(note)


# ---------------------------------------------------------------- the commands

def check(root, runner):
    status, _ = full_check.run(root, kind="main-check", runner=runner)
    return status


def fix(root, runner):
    table = runs.load_config(root)
    remote = runs.remote_name(root)
    reason = not_ready(root, remote) or pull(root, remote)
    if reason:
        print(f"nightly: cannot fix: {reason}")
        return 1
    table = runs.load_config(root)
    head = runs.head_sha(root)
    red = newest_for(runs.records(root, fetch=True, table=table), head)
    if red is None or runs.passed(red):
        print(f"nightly: {full_check.short(head)} is not red on record; nothing to fix")
        return 0
    last, pending, attempts = fix_loop(root, table, red, runner)
    record_pending(root, pending)
    if runs.passed(last):
        print(f"nightly: green after {attempts} fix attempt(s)")
        return 0
    notify(table, f"{runs.project_name(root, table)}: main is red after {attempts} fix attempt(s): "
                  f"{', '.join(last.get('failed') or [])}")
    return 1


def deploy(root, runner, deploy_fixes=0):
    """The nightly run. ``deploy_fixes`` counts the times the agent has already been handed a failed deploy
    in this run; after each, the whole run starts again, so a fix that changed the default branch is checked
    before it is deployed."""
    table = runs.load_config(root)
    project = runs.project_name(root, table)
    settings = table.get("deploy") or {}
    if not settings.get("nightly", True):
        print("nightly: the nightly deploy is switched off (deploy.nightly)")
        return 0
    remote = runs.remote_name(root)
    reason = not_ready(root, remote) or pull(root, remote)
    if reason:
        notify(table, f"{project}: not deployed tonight: {reason}")
        return 1
    table = runs.load_config(root)
    if not (table.get("deploy") or {}).get("nightly", True):
        print("nightly: the nightly deploy was switched off in the pulled revision")
        return 0
    head = runs.head_sha(root)
    deployed = next((record for record in runs.records(root, fetch=True, table=table) if record.get("deployed") is True), None)
    if deployed and (deployed.get("sha") == head or runs.is_ancestor(root, head, deployed["sha"])):
        print(f"nightly: nothing new since the last deploy ({full_check.short(deployed['sha'])}, {deployed.get('date', '?')})")
        return 0
    status, checked = full_check.run(root, kind="nightly-deploy", runner=runner, record=False)
    if checked is None and status != 0:
        notify(table, f"{project}: not deployed tonight: the checks could not run")
        return 1
    if checked is None:   # the commit had passed already: this record carries only the deploy
        checked = {"kind": "nightly-deploy", "sha": head, "runner": runner or "local", "note": "the checks had passed on this commit"}
    pending, attempts = checked, int(checked.get("fix_attempts") or 0)
    if not runs.passed(checked):
        record_pending(root, checked, deployed=False)
        checked, pending, attempts = fix_loop(root, table, checked, runner)
    if not runs.passed(checked):
        record_pending(root, pending, deployed=False)
        notify(table, f"{project}: not deployed tonight: main is red after {attempts} fix attempt(s): "
                      f"{', '.join(checked.get('failed') or [])}")
        return 1
    table = runs.load_config(root)
    settings = table.get("deploy") or {}
    if not settings.get("nightly", True):
        record_pending(root, pending, deployed=False, note="deploy.nightly switched off")
        return 0
    command = (settings.get("command") or "").strip()
    if not command:
        record_pending(root, pending, deployed=False, note="deploy.command is blank")
        notify(table, f"{project}: not deployed tonight: deploy.command is blank")
        return 0
    verified = checked.get("sha")
    reason = release_problem(root, remote, verified)
    if reason:
        record_pending(root, pending, deployed=False, note=reason)
        notify(table, f"{project}: not deployed tonight: {reason}")
        return 1
    print(f"nightly: deploying {full_check.short(verified)}: {command}")
    status, _ = full_check.stream(root, ["sh", "-c", command], DEPLOY_LOG)
    fixer = table.get("fixer") or {}
    agent, limit = (fixer.get("command") or "").strip(), int(fixer.get("attempts", 2))
    if status != 0 and agent and deploy_fixes < limit:
        record_pending(root, pending, sha=verified, deployed=False,
                       note=f"the deploy command exited {status}; handed to the agent")
        print(f"nightly: deploy fix attempt {deploy_fixes + 1} of {limit}: {agent}")
        full_check.stream(root, shlex.split(agent) + [deploy_fix_prompt(root, command, status)], FIX_LOG)
        return deploy(root, runner, deploy_fixes + 1)
    record_pending(root, pending, sha=verified, deployed=status == 0,
                   note="" if status == 0 else f"the deploy command exited {status}")
    if status != 0:
        notify(table, f"{project}: not deployed tonight: the deploy command exited {status} after {deploy_fixes} "
                      f"fix attempt(s) (the output is in {os.path.join(runs.git_dir(root), runs.GATE_DIR, DEPLOY_LOG)})")
        return 1
    print("nightly: deployed")
    return 0


def standing(root):
    """``(red line, pending line)`` for the remote's default branch; each None when it has nothing to say."""
    table = runs.load_config(root)
    tip = default_tip(root, runs.remote_name(root))
    all_records = runs.records(root, fetch=True, table=table)
    return red(root, all_records, tip), pending_line(root, all_records, tip, table)


def red(root, all_records=None, tip=None):
    """The session-start line: one line when the newest record for the remote's default branch is red."""
    tip = tip or default_tip(root, runs.remote_name(root))
    record = runs.covering(root, runs.records(root, fetch=True) if all_records is None else all_records, tip)
    if record is None or runs.passed(record):
        return None
    tests = record.get("failed_tests") or []
    return (f"The default branch is RED on record: {full_check.describe(record)}"
            + (f"; failed test files: {' '.join(tests[:10])}" if tests else "")
            + ". Report the failure. Fix it only if authorized, running the failed tests and related checks.")


# ---------------------------------------------------------------- schedule

def schedule_values(root, table):
    layout = layout_table.load(root)
    hour, minute = ((table.get("deploy") or {}).get("time") or "02:30").split(":")
    project = re.sub(r"[^A-Za-z0-9.-]+", "-", runs.project_name(root, table)).strip("-") or "project"
    return {"label": f"coast-eng-standards.nightly.{project}", "python": sys.executable or "python3",
            "nightly": os.path.join(root, layout.value("checks_dir"), "nightly.py"), "root": root,
            "hour": str(int(hour)), "minute": str(int(minute)),
            "log": os.path.join(runs.git_dir(root), runs.GATE_DIR, NIGHTLY_LOG),
            "path": os.environ.get("PATH", "/usr/bin:/bin")}


def launchd(values, raw=False):
    """The launchd agent (``~/Library/LaunchAgents/<label>.plist``). ``raw`` leaves the values unescaped
    (the placeholders of the example file)."""
    v = values if raw else {key: escape(value) for key, value in values.items()}
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<!-- The nightly run of the Coast Engineering Standards: checks the default branch, fixes it when red, deploys when green.
     Save as ~/Library/LaunchAgents/{v['label']}.plist, then: launchctl load ~/Library/LaunchAgents/{v['label']}.plist
     launchd starts a missed run when the Mac wakes. Printed by: nightly.py schedule --print launchd -->
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>{v['label']}</string>
  <key>ProgramArguments</key>
  <array>
    <string>{v['python']}</string>
    <string>{v['nightly']}</string>
    <string>deploy</string>
    <string>--runner</string>
    <string>launchd</string>
  </array>
  <key>WorkingDirectory</key>
  <string>{v['root']}</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key>
    <string>{v['path']}</string>
  </dict>
  <key>StartCalendarInterval</key>
  <dict>
    <key>Hour</key>
    <integer>{v['hour']}</integer>
    <key>Minute</key>
    <integer>{v['minute']}</integer>
  </dict>
  <key>StandardOutPath</key>
  <string>{v['log']}</string>
  <key>StandardErrorPath</key>
  <string>{v['log']}</string>
</dict>
</plist>
"""


def cron(values):
    q = {key: shlex.quote(value) for key, value in values.items()}
    return (f"# The nightly run of the Coast Engineering Standards (add with: crontab -e). Printed by: nightly.py schedule --print cron\n"
            f"{values['minute']} {values['hour']} * * * cd {q['root']} && PATH={q['path']} {q['python']} {q['nightly']} "
            f"deploy --runner cron >> {q['log']} 2>&1\n")


def systemd(values):
    name = values["label"].replace(".", "-")
    q = {key: shlex.quote(value) for key, value in values.items()}
    return f"""# The nightly run of the Coast Engineering Standards, as a systemd user timer. Printed by: nightly.py schedule --print systemd
# Save the two units below, then: systemctl --user daemon-reload && systemctl --user enable --now {name}.timer

# ~/.config/systemd/user/{name}.service
[Unit]
Description=Coast Engineering Standards nightly run ({values['label']})

[Service]
Type=oneshot
WorkingDirectory={values['root']}
Environment=PATH={values['path']}
ExecStart={q['python']} {q['nightly']} deploy --runner systemd
StandardOutput=append:{values['log']}
StandardError=append:{values['log']}

# ~/.config/systemd/user/{name}.timer
[Unit]
Description=Coast Engineering Standards nightly run ({values['label']}) at {int(values['hour']):02d}:{int(values['minute']):02d}

[Timer]
OnCalendar=*-*-* {int(values['hour']):02d}:{int(values['minute']):02d}:00
Persistent=true

[Install]
WantedBy=timers.target
"""


SCHEDULERS = {"launchd": launchd, "cron": cron, "systemd": systemd}


# ---------------------------------------------------------------- the command line

def main(argv=None):
    parser = argparse.ArgumentParser(prog="nightly.py", description="A red default branch, and the nightly deploy.")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("check", "fix", "deploy", "verify"):
        sub.add_parser(name).add_argument("--runner")
    schedule = sub.add_parser("schedule")
    schedule.add_argument("--print", dest="form", required=True, choices=sorted(SCHEDULERS))
    sub.add_parser("red").add_argument("--pending", action="store_true")
    sub.add_parser("pending")
    args = parser.parse_args(argv)
    root = runs.project_root()
    if not root:
        print("nightly: not inside a git checkout", file=sys.stderr)
        return 1
    if args.command == "check":
        return check(root, args.runner)
    if args.command == "fix":
        return fix(root, args.runner)
    if args.command == "deploy":
        return deploy(root, args.runner)
    if args.command == "verify":
        return verify(root, args.runner)
    if args.command == "schedule":
        print(SCHEDULERS[args.form](schedule_values(root, runs.load_config(root))), end="")
        return 0
    red_line, pending = standing(root)
    for line in ([red_line] if args.command == "red" else []) + ([pending] if args.command == "pending" or args.pending else []):
        if line:
            print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
