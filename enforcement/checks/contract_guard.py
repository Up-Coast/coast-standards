#!/usr/bin/env python3
"""Check that designated contract evidence is unchanged between two exact commits.

Invoke this copy from a trusted installation with the project as the working directory.
The trusted runner supplies both commit IDs, literal protected paths and a verifier.
Only --verify runs code. Run untrusted candidates in a disposable sandbox without secrets.
"""

import argparse
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys


def git(*args):
    result = subprocess.run(["git", "--no-replace-objects", *args], capture_output=True)
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace").strip() or "cannot read Git objects")
    return result.stdout


def tree(commit):
    """Read raw entries from the commit. No working-tree state, filters or rename detection."""
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit) or git("cat-file", "-t", commit) != b"commit\n":
        raise ValueError(f"expected a full commit ID, got {commit!r}")
    entries = {}
    for row in git("ls-tree", "--full-tree", "-rz", commit).split(b"\0"):
        if row:
            info, path = row.split(b"\t", 1)
            entries[path.decode("utf-8", "surrogateescape")] = info
    return entries


def compare(base, candidate, paths):
    """Find changes to the exact files or subtrees specified by the trusted runner."""
    old, new = tree(base), tree(candidate)
    protected = set()
    for path in paths:
        clean = PurePosixPath(path)
        if clean.is_absolute() or ".." in clean.parts or not clean.parts or str(clean) != path:
            raise ValueError(f"use a literal repository-relative path without a trailing slash: {path!r}")
        matches = {name for name in old if name == path or name.startswith(path + "/")}
        if not matches:
            raise ValueError(f"protected path absent from the baseline: {path!r}")
        for name in matches:
            if not old[name].startswith((b"100644 blob ", b"100755 blob ")):
                raise ValueError(f"baseline evidence must be regular files: {name!r}")
        protected.update(matches)
        protected.update(name for name in new if name == path or name.startswith(path + "/"))
    changed = sorted(name for name in protected if old.get(name) != new.get(name))
    return {"base": base, "candidate": candidate, "paths": paths, "changed": changed}


def require_checkout(candidate):
    """A verifier must see the candidate in a clean checkout at the project root."""
    if git("rev-parse", "--show-prefix").strip() or git("rev-parse", "HEAD").decode().strip() != candidate:
        raise ValueError("run at the project root with the exact candidate checked out")
    if git("status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignore-submodules=none"):
        raise ValueError("contract verification requires a clean, isolated checkout")


def verify(args):
    report = compare(args.base, args.candidate, args.paths)
    report["verification"] = "not-run"
    if report["changed"]:
        print("Contract evidence changed. Review the named paths against the approved requirements.", file=sys.stderr)
        return report, 1
    if args.evidence_only:
        return report, 0
    if not args.verify:
        raise ValueError("--verify needs a trusted command")
    program = Path(args.verify[0])
    if not program.is_absolute() or program.resolve().is_relative_to(Path.cwd()):
        raise ValueError("use an absolute verifier executable from outside the candidate checkout")
    require_checkout(args.candidate)
    result = subprocess.run(args.verify, stdin=subprocess.DEVNULL, stdout=sys.stderr)
    require_checkout(args.candidate)
    report["verification"] = "passed" if result.returncode == 0 else "failed"
    return report, 0 if result.returncode == 0 else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", help="approved full commit ID")
    parser.add_argument("candidate", help="proposed full commit ID")
    parser.add_argument("paths", nargs="+", help="protected file or folder relative to the repository root")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--evidence-only", action="store_true", help="compare files only, without verifying behaviour")
    mode.add_argument("--verify", nargs=argparse.REMAINDER, help="last option, followed by the trusted verifier and its arguments")
    args = parser.parse_args()
    try:
        report, status = verify(args)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(report, sort_keys=True))
    return status


if __name__ == "__main__":
    sys.exit(main())
