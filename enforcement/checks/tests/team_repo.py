"""A throwaway project for the team-model tests (test_runs, test_full_check, test_nightly):
a working checkout with a bare remote, a stub battery in place of the pre-push hook (through
COAST_STANDARDS_FULL_COMMAND), and stub fixer, notify and deploy commands that log what they were given.

The stub battery reads the committed file ``battery-state`` (``green`` or ``red``; the
environment's STUB_STATE wins) and prints the lines the real hook prints in ``--full`` mode:
``gate-time <seat> <seconds> <ok|failed>`` and ``gate-failed-test <path>``. Every call is
logged as one JSON line (its arguments and the contents of its ``--retry-tests`` listing).
"""

import json
import os
import subprocess
import sys
import tempfile

CHECKS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if CHECKS_DIR not in sys.path:
    sys.path.insert(0, CHECKS_DIR)

STUB_BATTERY = r'''
import json, os, sys
args = sys.argv[1:]
retry = None
if "--retry-tests" in args:
    with open(args[args.index("--retry-tests") + 1]) as handle:
        retry = handle.read().split()
with open(os.environ["STUB_LOG"], "a") as handle:
    handle.write(json.dumps({"args": args, "retry": retry}) + "\n")
state = os.environ.get("STUB_STATE") or open("battery-state").read().strip()
print("gate: build")
print("gate-time build 3 ok")
print("gate-time jscpd 0 skipped")
if state == "red":
    print(" FAIL  tests/a.test.ts > adds two numbers")
    print("gate-time tests 5 failed")
    print("gate-failed-test tests/a.test.ts")
    sys.exit(1)
print("gate-time tests 5 ok")
'''

# The fixer: with --noop it changes nothing; with --no-push it commits but its push never lands; otherwise it makes the battery green, commits and pushes.
STUB_FIXER = r'''
import os, subprocess, sys
with open(os.environ["FIXER_LOG"], "a") as handle:
    handle.write(sys.argv[-1].replace("\n", " | ") + "\n")
if "--noop" not in sys.argv[1:-1]:
    with open("battery-state", "w") as handle:
        handle.write("green\n")
    subprocess.run(["git", "commit", "-qam", "fix the failing test"], check=True)
    if "--no-push" not in sys.argv[1:-1]:
        subprocess.run(["git", "push", "-q", "origin", "HEAD:main"], check=True)
'''

STUB_NOTIFY = r'''
import os, sys
with open(os.environ["NOTIFY_LOG"], "a") as handle:
    handle.write(sys.argv[-1] + "\n")
'''


def clean_env(**overrides):
    env = {key: value for key, value in os.environ.items() if not key.startswith(("GIT_", "COAST_STANDARDS_"))}
    env.pop("CLAUDECODE", None)
    env.update({"GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@x", "GIT_COMMITTER_NAME": "T",
                "GIT_COMMITTER_EMAIL": "t@x", "PYTHONDONTWRITEBYTECODE": "1"})
    env.update({key: value for key, value in overrides.items() if value is not None})
    return env


def sh(cwd, *args, env=None, check=True):
    done = subprocess.run(args, cwd=cwd, capture_output=True, text=True, env=env or clean_env())
    if check and done.returncode != 0:
        raise RuntimeError(f"{args} failed:\n{done.stdout}\n{done.stderr}")
    return done.stdout.strip()


class TeamRepo:
    """A checkout on ``main`` with ``origin`` a bare repository, and the stubs beside it."""

    def __init__(self, config=None, state="green", remote=True, fixer_args=""):
        self.dir = tempfile.TemporaryDirectory()
        base = os.path.realpath(self.dir.name)
        self.path = os.path.join(base, "project")
        self.bare = os.path.join(base, "remote.git")
        self.logs = {name: os.path.join(base, f"{name}.log") for name in ("stub", "fixer", "notify", "deploy")}
        self.scripts = {}
        for name, text in (("battery", STUB_BATTERY), ("fixer", STUB_FIXER), ("notify", STUB_NOTIFY)):
            self.scripts[name] = os.path.join(base, f"stub_{name}.py")
            with open(self.scripts[name], "w", encoding="utf-8") as handle:
                handle.write(text)
        os.makedirs(self.path)
        sh(self.path, "git", "init", "-q", "-b", "main")
        sh(self.path, "git", "config", "user.name", "T")
        sh(self.path, "git", "config", "user.email", "t@x")
        table = {"fixer": {"command": f"{sys.executable} {self.scripts['fixer']} {fixer_args}".strip(), "attempts": 2},
                 "notify": {"command": f"{sys.executable} {self.scripts['notify']}"},
                 "deploy": {"command": f"echo deployed >> {self.logs['deploy']}"}}
        for key, value in (config or {}).items():
            table[key] = {**table.get(key, {}), **value} if isinstance(value, dict) else value
        self.write(".coast-eng-standards/config.json", json.dumps(table, indent=2))
        self.write("battery-state", state + "\n")
        self.write("src/a.ts", "export const a = 1\n")
        self.commit("start")
        if remote:
            sh(base, "git", "init", "-q", "--bare", "-b", "main", self.bare)
            self.git("remote", "add", "origin", self.bare)
            self.git("push", "-q", "-u", "origin", "main")
            self.git("remote", "set-head", "origin", "main")

    def cleanup(self):
        self.dir.cleanup()

    def env(self, **overrides):
        return clean_env(COAST_STANDARDS_FULL_COMMAND=f"{sys.executable} {self.scripts['battery']}", STUB_LOG=self.logs["stub"],
                         FIXER_LOG=self.logs["fixer"], NOTIFY_LOG=self.logs["notify"], **overrides)

    def git(self, *args, check=True):
        return sh(self.path, "git", *args, env=self.env(), check=check)

    def write(self, relative, content):
        full = os.path.join(self.path, relative)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as handle:
            handle.write(content)

    def commit(self, message, push=False):
        sh(self.path, "git", "add", "-A")
        sh(self.path, "git", "commit", "-q", "-m", message)
        if push:
            self.git("push", "-q", "origin", "HEAD:main")
        return self.head()

    def set_state(self, state, push=True):
        self.write("battery-state", state + "\n")
        return self.commit(f"battery {state}", push=push)

    def head(self):
        return sh(self.path, "git", "rev-parse", "HEAD")

    def run(self, module, *args, **env):
        """``(status, stdout, stderr)`` of ``python3 <checks>/<module>.py args`` in the checkout."""
        done = subprocess.run([sys.executable, os.path.join(CHECKS_DIR, f"{module}.py"), *args], cwd=self.path,
                              capture_output=True, text=True, env=self.env(**env))
        return done.returncode, done.stdout, done.stderr

    def lines(self, name):
        try:
            with open(self.logs[name], encoding="utf-8") as handle:
                return [line.rstrip("\n") for line in handle if line.strip()]
        except OSError:
            return []

    def battery_calls(self):
        return [json.loads(line) for line in self.lines("stub")]

    def local_records(self):
        common = sh(self.path, "git", "rev-parse", "--path-format=absolute", "--git-common-dir")
        try:
            with open(os.path.join(common, "coast-eng-standards-gate", "runs.jsonl"), encoding="utf-8") as handle:
                return [json.loads(line) for line in handle if line.strip()]
        except OSError:
            return []

    def branch_records(self, branch="coast-eng-standards-runs"):
        text = sh(self.bare, "git", "show", f"{branch}:runs.jsonl", check=False)
        return [json.loads(line) for line in text.splitlines() if line.strip()]
