#!/usr/bin/env python3
"""Generate a local, searchable module and declaration reference from project sources.

Run from the repository root. --write refreshes the local Markdown and JSON copies.
--check returns 1 on missing module overviews or undocumented named functions.
--deferred lists declared deferrals and possible stubs independently of module adoption.
Combine it with --check to fail on possible stubs or incomplete source inventory.
The report does not import or execute application code.
"""

from __future__ import annotations

import argparse
import ast
import html
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
import check_doc_comments as comments
import deferred_work
import import_matrix as matrix
import layout
import runs


def git(*args):
    return subprocess.check_output(["git", *args]).decode("utf-8")


def inventory(platform):
    """Use the import check's own module definitions on each platform."""
    table = matrix.read_kinds_file()
    kind = matrix.LAYOUT_OF_PLATFORM[platform]
    if kind == "node":
        return matrix.walk_node(table)[0]
    if kind == "python":
        return matrix.walk_python(table)[0]
    if kind == "swift":
        return matrix.walk_swift(table)
    return matrix.walk_gradle(table)


def python_symbols(source):
    """Include private and nested functions and preserve the actual docstrings."""
    class Visitor(ast.NodeVisitor):
        def __init__(self):
            self.parents = []
            self.rows = []

        def declare(self, node):
            self.parents.append(node.name)
            kind = "class" if isinstance(node, ast.ClassDef) else "func"
            self.rows.append((".".join(self.parents), kind, node.lineno, ast.get_docstring(node) or ""))
            self.generic_visit(node)
            self.parents.pop()

        visit_ClassDef = visit_FunctionDef = visit_AsyncFunctionDef = declare

    visitor = Visitor()
    visitor.visit(ast.parse(source))
    return visitor.rows


def flatten(declarations, parent=""):
    for item in declarations:
        name = parent + item.name
        yield name, item.kind, item.line, item.doc
        yield from flatten(item.members, name + ".")


def symbols(source, language):
    if language == "python":
        return python_symbols(source)
    if language == "swift":
        return flatten(comments.swift_declarations(source))
    if language == "typescript":
        return flatten(comments.ts_declarations(source, include_internal=True))
    return flatten(comments.kotlin_java_declarations(source, language))


def safe_file(path):
    """Ignore links out of a source tree, including links in a parent directory."""
    file = Path(path)
    return file.is_file() and file.resolve() == file.absolute()


def overview(root, files):
    """Prefer a module's own guide. Use the existing README when it already serves that purpose."""
    for name in ("MODULE.md", "README.md"):
        path = str(Path(root) / name)
        if path in files and safe_file(path):
            text = Path(path).read_text(encoding="utf-8")
            paragraphs = re.split(r"\n[ \t]*\n", text)
            for paragraph in paragraphs:
                prose = " ".join(line.strip() for line in paragraph.splitlines() if not line.startswith("#")).strip()
                if prose and not prose.startswith(("<", "!", "[!", "*Last updated", "```", "|")):
                    return {"path": path, "summary": prose}
    return None


def product_source(path):
    """Omit build output and tool configuration, including the installer’s ESLint seed."""
    if not comments.is_product_source(path):
        return False
    parts = path.split("/")
    if any(part in matrix.HEAVY_DIRECTORIES for part in parts[:-1]):
        return False
    if path.endswith(matrix.NODE_EXTENSIONS):
        if parts[0] in ("coverage", "out"):
            return False
        if parts[-1].rsplit(".", 1)[0] in ("eslint.config", "prettier.config", "jest.config",
                                          "vitest.config", "playwright.config"):
            return False
    return True


def collect(platform, deferred_only=False):
    settings = layout.load()
    paths = set(git("ls-files", "--cached", "--others", "--exclude-standard", "-z").split("\0")) - {""}
    ignores = tuple(settings.value(key).rstrip("/") + "/" for key in
                    ("state_dir", "checks_dir", "hooks_dir", "skills_dir", "session_hook_dir"))
    modules = {} if deferred_only else inventory(platform)
    owners = {file: module for module in modules.values() for file in module.files}
    groups, missing, problems, deferred = {}, [], [], []
    scanned = False
    for path in sorted(paths):
        if path.startswith(ignores) or not product_source(path):
            continue
        language = comments.language_of(path)
        if language not in comments.PLATFORM_LANGUAGES[platform]:
            continue
        if not safe_file(path):
            if os.path.lexists(path):
                problems.append(f"{path}: skipped linked or non-regular source")
            continue
        try:
            source = Path(path).read_text(encoding="utf-8")
            deferred.extend(dict(path=path, **r) for r in deferred_work.inspect(path, source, strict=True))
            scanned = True
        except (UnicodeError, OSError, SyntaxError, ValueError) as error:
            problems.append(f"{path}: {error}")
            continue
        if deferred_only:
            continue
        module = owners.get(path)
        key = module.root if module else "(unassigned)"
        if key not in groups:
            guide = overview(key, paths) if module else None
            groups[key] = {"kind": module.kind if module else "unassigned", "guide": guide,
                           "entries": sorted(module.front_doors) if module and module.front_doors is not None else None,
                           "files": {}}
            if module and not guide:
                missing.append(f"{key}: missing module overview")
        if not module:
            problems.append(f"{path}: no module assigned by the import check")
        rows = groups[key]["files"][path] = []
        try:
            for name, kind, line, doc in symbols(source, language):
                text = (doc or "").strip()
                rows.append({"name": name, "kind": kind, "line": line, "doc": text})
                if not text and kind in ("func", "function", "init", "subscript", "deinit"):
                    missing.append(f"{path}:{line}: {name} needs a description")
        except (UnicodeError, OSError, SyntaxError, ValueError) as error:
            problems.append(f"{path}: {error}")
    if not scanned:
        problems.append("No product sources detected. Check the platform and source layout.")
    return {"platform": platform, "modules": groups, "missing": missing, "problems": problems, "deferred": deferred}


def literal(value):
    """Render code identifiers and paths as plain text even when they contain Markdown."""
    return "<code>" + html.escape(str(value)) + "</code>"


def capability_summary(report):
    """Show unresolved bodies and explicit deferrals separately, even without a tracker."""
    rows = report["deferred"]
    count = sum(r["status"] == "deferred" for r in rows)
    return f"{count} declared deferral(s), {len(rows) - count} possible unfinished function(s)."


def capability_lines(report):
    for r in report["deferred"]:
        detail = (f'{r["missing"]} | {r["fallback"]}' if r["status"] == "deferred" else r["issue"])
        yield f'{r["path"]}:{r["line"]} {r["name"]} [{r["status"]}] {detail}'


def markdown(report):
    groups = report["modules"]
    count = sum(len(rows) for group in groups.values() for rows in group["files"].values())
    lines = ["# Project reference", "", f'{report["platform"]} · Groups {len(groups)} · Declarations {count}', "",
             "Local source inventory including internal helpers. A listed declaration is not necessarily public.",
             "Check the source and consumer tests for behaviour. Review before sharing.", ""]
    if report["deferred"]:
        lines += ["## Deferred work and functions to review", "", capability_summary(report), ""]
        lines.extend("- " + literal(row) for row in capability_lines(report))
        lines.append("")
    for root, group in sorted(groups.items()):
        lines += ["## " + literal(root), "", "Kind " + literal(group["kind"]), ""]
        if group["guide"]:
            guide = group["guide"]
            lines += ["Module guide " + literal(guide["path"]), "", "<pre>" + html.escape(guide["summary"]) + "</pre>", ""]
        if group["entries"] is not None:
            lines += ["Public entry files " + (", ".join(map(literal, group["entries"])) or "missing"), ""]
        for path, rows in group["files"].items():
            lines += ["### " + literal(path), ""]
            for row in rows:
                lines += [f'**{literal(row["name"])}** · {row["kind"]} · line {row["line"]}', ""]
                if row["doc"]:
                    lines += ["<pre>" + html.escape(row["doc"]) + "</pre>", ""]
                else:
                    lines += ["No source description.", ""]
    lines += ["## Coverage gaps", ""]
    gaps = report["problems"] + report["missing"]
    lines += ["- " + literal(note) for note in gaps] if gaps else ["No gaps detected in the scanned declarations."]
    return "\n".join(lines) + "\n"


def write_local(report):
    directory = Path(git("rev-parse", "--absolute-git-dir").strip()) / runs.GATE_DIR
    directory.mkdir(parents=True, exist_ok=True)
    for name, content in [("reference.md", markdown(report)),
                          ("reference.json", json.dumps(report, indent=2, ensure_ascii=False) + "\n")]:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory, delete=False) as output:
            output.write(content)
        os.replace(output.name, directory / name)
    print(capability_summary(report))
    print(f"Project reference in {directory}/reference.md and reference.json. "
          f"{len(report['missing'])} documentation gap(s), {len(report['problems'])} inventory issue(s).")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--platform", choices=matrix.LAYOUT_OF_PLATFORM)
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true")
    output.add_argument("--write", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--deferred", action="store_true", help="report current deferrals and possible stubs")
    args = parser.parse_args()
    try:
        os.chdir(git("rev-parse", "--show-toplevel").strip())
        platform = args.platform or Path(layout.load().state_file("platform")).read_text(encoding="utf-8").strip()
        if platform not in matrix.LAYOUT_OF_PLATFORM:
            parser.error(f"unknown platform {platform!r}")
        report = collect(platform, deferred_only=args.deferred)
        if args.deferred:
            if args.write:
                parser.error("--write always includes deferrals. Omit --deferred to refresh the full reference.")
            if args.json:
                print(json.dumps({k: report[k] for k in ("platform", "deferred", "problems")}, ensure_ascii=False))
            else:
                print(capability_summary(report))
                for row in capability_lines(report):
                    print(row)
                for problem in report["problems"]:
                    print(problem)
            return int(args.check and bool(report["problems"] or
                                          any(r["status"] == "review" for r in report["deferred"])))
        if args.write:
            write_local(report)
        elif args.json:
            print(json.dumps(report, ensure_ascii=False))
        elif args.check:
            for gap in report["problems"] + report["missing"]:
                print(gap)
        else:
            print(markdown(report), end="")
        return int(args.check and bool(report["missing"] or report["problems"]))
    except (OSError, UnicodeError, ValueError, subprocess.CalledProcessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    sys.exit(main())
