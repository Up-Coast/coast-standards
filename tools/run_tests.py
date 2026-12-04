#!/usr/bin/env python3
"""Run the enforcement layer's tests, several batches at a time.

    python3 tools/run_tests.py                 every test, in parallel
    python3 tools/run_tests.py --jobs 2        at most two batches at once
    python3 tools/run_tests.py test_scope      only the tests of the named test files

Most of these tests start git, sh and Python subprocesses and wait for them, so one process
running them in order spends its time waiting. The tests of each class are cut into batches
of six, and each batch runs in its own ``python3 -m unittest`` process. The exit status is 0
only when every batch passed. A failing batch prints its whole output; the last line is the
total.
Standard library only.
"""

import argparse
import concurrent.futures
import os
import subprocess
import sys
import time
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS_DIR = os.path.join("enforcement", "checks", "tests")
DEFAULT_JOBS = max(2, min(6, (os.cpu_count() or 4) // 2))
BATCH = 6


def test_batches(only):
    """Every test id under the tests folder, grouped by class and cut into batches of BATCH."""
    tests_root = os.path.join(REPO_ROOT, TESTS_DIR)
    sys.path.insert(0, tests_root)
    suite = unittest.TestLoader().discover(tests_root, pattern="test_*.py", top_level_dir=tests_root)
    by_class = {}

    def walk(node):
        for item in node:
            if isinstance(item, unittest.TestSuite):
                walk(item)
            else:
                by_class.setdefault(f"{type(item).__module__}.{type(item).__name__}", []).append(item.id())

    walk(suite)
    if "unittest.loader._FailedTest" in by_class:
        raise SystemExit("run_tests: a test file did not import; run python3 -m unittest discover to see why")
    batches = []
    for name, ids in sorted(by_class.items()):
        if only and name.split(".")[0] not in only:
            continue
        for index in range(0, len(ids), BATCH):
            batches.append((name, ids[index:index + BATCH]))
    return sorted(batches, key=lambda batch: -len(batch[1]))


def run_batch(batch):
    name, ids = batch
    started = time.time()
    done = subprocess.run([sys.executable, "-m", "unittest", *ids], cwd=os.path.join(REPO_ROOT, TESTS_DIR),
                          capture_output=True, text=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    return name, len(ids), done.returncode, done.stdout + done.stderr, time.time() - started


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run the enforcement layer's tests, several batches at a time.")
    parser.add_argument("files", nargs="*", help="test file names without .py (default: all)")
    parser.add_argument("--jobs", type=int, default=DEFAULT_JOBS, help=f"batches run at once (default {DEFAULT_JOBS})")
    args = parser.parse_args(argv)
    batches = test_batches({name.removesuffix(".py") for name in args.files})
    if not batches:
        print("run_tests: no test matched", file=sys.stderr)
        return 1
    started = time.time()
    failed = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        for name, count, status, output, seconds in pool.map(run_batch, batches):
            if status != 0:
                failed += 1
                print(f"FAIL {name} ({count} tests, {seconds:.0f} s)\n{output}", flush=True)
    total = sum(len(ids) for _, ids in batches)
    print(f"{total} tests in {len(batches)} batches, {time.time() - started:.0f} s, {failed} batch(es) failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
