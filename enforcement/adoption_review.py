#!/usr/bin/env python3
"""Where an existing project stands against the standards, measured without writing anything.

    adoption_review.py --platform <p>        run from the project's root

``adopt.py --dry-run`` prints this after its list of files. Every line comes from a check the
release already ships, run from the release's own checks folder against the project as it is:

* the rules scanner over the whole tree (``check_rules.py --tree``) and over every code file as
  if its lines were new (``--files``): what the rules would refuse if the code were written today;
* the module walk (``import_matrix.py``): the modules the checks recognise, their kinds, and the
  entry, layering and cycle failures between them;
* the project reference (``project_docs.py --check`` and ``--deferred``): documentation gaps,
  declared deferrals and possible stubs;
* the test files the path classes find, and for an Xcode project what its files prove about its
  test targets (``xcode_graph.py describe``);
* whether an owners file exists.

It writes no file, installs nothing and starts no build. It ends with what it did not measure
and what only a reviewer can judge. It is a measurement: it never says a project complies.
Stdlib only.
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
CHECKS_DIR = os.path.join(HERE, "checks")
sys.path.insert(0, CHECKS_DIR)

OWNERS_FILES = ("CODEOWNERS", ".github/CODEOWNERS", "docs/CODEOWNERS")
FILES_PER_SCAN = 300
SHOWN = 8


def run_check(name, *args):
    """One shipped check, run from the release against this folder. Returns ``(status, output)``."""
    done = subprocess.run([sys.executable, os.path.join(CHECKS_DIR, name), *args], capture_output=True, text=True,
                          env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    return done.returncode, done.stdout + done.stderr


def row(label, words):
    return f"  {label:<22} {words}"


def some(items, limit=SHOWN):
    items = list(items)
    return ", ".join(items[:limit]) + (f", and {len(items) - limit} more" if len(items) > limit else "")


def scanner_report(out):
    """The scanner's closing report line as a table, or None. A run that ended without one did
    not finish, whatever its exit status, so its silence is never read as nothing found."""
    try:
        report = json.loads(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return None
    return report if isinstance(report, dict) and "result" in report else None


def last_line(out, status):
    return out.strip().splitlines()[-1] if out.strip() else f"exit {status}"


def layout_row(state_dir):
    """Which installation the measurement read. adopt.py points the state folder at an older
    installation's folder, so its module declarations, path classes and baselines count."""
    import layout

    current = layout.defaults()["state_dir"]
    version_file = os.path.join(state_dir, "standards-version")
    if not os.path.isfile(version_file):
        return row("installation", "none yet: the rules are measured with every default on")
    with open(version_file, encoding="utf-8") as handle:
        version = handle.read().strip()
    if state_dir != current:
        return row("installation", f"version {version} in {state_dir}, the older layout: the install moves it to {current} first. "
                                   "Its settings, module declarations and baselines were read from there")
    return row("installation", f"version {version} in {state_dir}, the current layout")


def scan_rows(platform, code_files):
    import check_rules

    rows = []
    status, out = run_check("check_rules.py", "--tree", "--platform", platform)
    counted = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) > 4 and parts[1] == "ratchet" and parts[3].isdigit() and int(parts[3]) > 0:
            counted[parts[2].rstrip(":")] = int(parts[3])
    report = scanner_report(out)
    if report is None:
        return [row("rules, whole tree", f"NOT MEASURED: the scanner did not finish ({last_line(out, status)})"),
                row("rules, existing code", "NOT MEASURED: the scanner did not finish")]
    tree = report.get("failures", [])
    by_tree_rule = collections.Counter(failure.get("id", "?") for failure in tree)
    words = f"{len(tree)} refusal(s)"
    if tree:
        words += (f" in {len({failure.get('path') for failure in tree})} file(s): {some(f'{name} {count}' for name, count in by_tree_rule.most_common())}. "
                  "With the checks installed, a push to the default branch is refused until these are fixed or a person excuses them")
    rows.append(row("rules, whole tree", words
                    + (f"; counted against a baseline: {some(f'{name} {count}' for name, count in sorted(counted.items()))}" if counted else "")))
    by_rule, unread = collections.Counter(), 0
    for start in range(0, len(code_files), FILES_PER_SCAN):
        status, out = run_check("check_rules.py", "--files", *code_files[start:start + FILES_PER_SCAN], "--platform", platform)
        report = scanner_report(out)
        if report is None:
            unread += 1
            continue
        by_rule.update(failure.get("id", "?") for failure in report.get("failures", []))
    words = (f"{sum(by_rule.values())} line(s) in {len(code_files)} code file(s) that the rules refuse when written today"
             + (f": {some(f'{name} {count}' for name, count in by_rule.most_common())}" if by_rule else ""))
    if unread:
        words = (f"NOT MEASURED for {unread} of {-(-len(code_files) // FILES_PER_SCAN)} group(s) of files: the scanner did not finish. "
                 f"In the rest: {words}")
    # A rule the whole-tree scan also reports is judged on every line of a changed file, not on the added lines alone.
    whole_file = sorted(set(by_rule) & set(by_tree_rule))
    rows.append(row("rules, existing code", words + ". A commit is judged on the lines it adds, so each of these waits until its line is next edited"
                    + (f". The exception is {some(whole_file)}: a commit that changes a file is refused on every such line in that file" if whole_file else "")))
    return rows


def module_rows(platform):
    import import_matrix

    try:
        modules = import_matrix.recognised(platform)
        failures, layout, judged = import_matrix.failures_for(platform)
    except (SystemExit, Exception) as error:  # noqa: BLE001 — a project the walk cannot read is reported, never a crash of the preview
        return [row("modules", f"NOT MEASURED: the module walk stopped ({error})")]
    kinds = collections.Counter(kind for _name, kind, _root in modules)
    rows = [row("modules", (f"{len(modules)} recognised under the {layout} layout: {some(f'{name} ({kind})' for name, kind, _root in modules)}"
                            if modules else f"none recognised under the {layout} layout")
                + ". This is what the checks recognise today, not a number to reach: no rule sets a module count, and a count of "
                  "folders is not a count of modules")]
    if not judged:
        rows.append(row("module rules", "NOT JUDGED: no feature module is recognised, so entries, layering and cycles are not checked. "
                                        "Deciding the modules is design work for a person"))
    else:
        by_kind = collections.Counter(words.rsplit("[", 1)[-1].rstrip("]") for _path, words in failures)
        rows.append(row("module rules", f"{len(failures)} failure(s)" + (f": {some(f'{kind} {count}' for kind, count in by_kind.most_common())}" if failures else "")
                        + f"; {kinds.get('interface', 0)} interface module(s). Whether each public interface is the designed one is a reviewer's call"))
    return rows


def docs_rows(platform):
    status, out = run_check("project_docs.py", "--platform", platform, "--check")
    gaps = [line for line in out.splitlines() if line.strip()]
    if status not in (0, 1):
        rows = [row("documentation", f"NOT MEASURED: the reference did not build ({last_line(out, status)})")]
    else:
        overviews = sum("missing module overview" in line for line in gaps)
        rows = [row("documentation", f"{len(gaps) if status else 0} gap(s)" + (f": {overviews} missing module overview(s), "
                                     f"{len(gaps) - overviews} undocumented declaration(s)" if status else ""))]
    status, out = run_check("project_docs.py", "--platform", platform, "--deferred")
    rows.append(row("unfinished work", out.strip().splitlines()[-1] if status == 0 and out.strip() else "NOT MEASURED: the inventory did not run"))
    return rows


def test_rows(platform, test_files):
    rows = [row("tests", f"{len(test_files)} test file(s) found by the path classes" + ("" if test_files else ": nothing proves any behaviour yet")
                + ". Whether they pass, and what they cover, is not measured here")]
    if platform in ("ios", "macos") and not os.path.isfile("Package.swift"):
        import xcode_graph

        rows += [row("xcode tests", line.strip()) for line in xcode_graph.describe(".") if line.startswith(("test targets", "no test target", "xcode:"))]
    return rows


def lines(platform):
    import check_rules

    signatures, paths_table = check_rules.load_tables(platform)
    del signatures
    tracked = check_rules.project_files(False)
    kinds = {path: paths_table.classify(path) for path in tracked if path.lower().endswith(tuple(paths_table.extensions))}
    code_files = sorted(path for path in kinds if os.path.isfile(path))
    test_files = sorted(path for path, kind in kinds.items() if kind == "tests")
    owners = [path for path in OWNERS_FILES if os.path.isfile(path)]
    found = ["Where this project stands. Measured from the files as they are; nothing was written, installed or built.",
             layout_row(check_rules.LAYOUT["state_dir"])]
    found += scan_rows(platform, code_files) + module_rows(platform) + docs_rows(platform) + test_rows(platform, test_files)
    found.append(row("ownership", (f"{some(owners)} exists" if owners else "no owners file (CODEOWNERS)")
                     + ". Who owns each module is not something a check reads"))
    found.append(row("not measured here", "the build and its warnings, lint, format, the tests' results and duplicated code. They need the "
                                           "project's tools: the install measures them into baselines, and the hooks run them"))
    found.append(row("for a reviewer", "the module boundaries and each module's public entry points, the data boundaries, the "
                                        "documentation's accuracy, what the tests prove, and who owns what"))
    found.append("This is a measurement, not a verdict. Installing the checks does not make existing code comply.")
    return found


def main(argv=None):
    parser = argparse.ArgumentParser(prog="adoption_review.py", description="Where a project stands, measured without writing anything.")
    parser.add_argument("--platform", required=True)
    args = parser.parse_args(argv)
    print("\n".join(lines(args.platform)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
