#!/usr/bin/env python3
"""What an Xcode project proves about which tests a change needs, and whether they ran.

    xcode_graph.py describe [--scheme NAME]
        what the project files say, read without changing anything: each target, its kind, what it
        depends on, the test targets the scheme runs, and what stops a narrow test selection
    xcode_graph.py select --scheme NAME --paths-from LISTING --to LISTING
        the pre-push hook's question: for the changed code paths in the first listing, write the
        ``-only-testing:`` arguments to the second and print shell assignments the hook evals:
            xcode_select=selected|none|whole
            xcode_select_reason='…'     why, in plain words (always printed by the hook)
            xcode_select_targets='A B'  the test targets selected
            xcode_select_notes='…'      what the scheme leaves out, if anything
    xcode_graph.py ran --bundle PATH.xcresult
        how many tests an ``xcodebuild test`` run executed, from its result bundle: one number on
        stdout, or nothing (exit 1) when the bundle cannot be read
    xcode_graph.py counted < log
        the same number from ``swift test`` output on stdin (XCTest and Swift Testing lines)

Selection rests on what the project declares, never on a file's name:

* a file belongs to the targets whose build phases list it, or whose synchronized folders hold it
  (``PBXFileSystemSynchronizedRootGroup``, with its membership exceptions);
* a target depends on the targets its ``PBXTargetDependency`` entries name, the targets whose
  products it links, its ``TestTargetID`` host, its ``TEST_TARGET_NAME``, and the targets whose
  module its own Swift files import (a framework found by implicit dependency is declared
  nowhere else);
* the tests a change needs are the test targets among the changed files' targets and everything
  that depends on them, kept only when the scheme's test action (or its default test plan) runs them;
* when every changed file is a test file that declares its own ``XCTestCase`` classes, those
  classes are selected instead of their whole target.

``whole`` is the conservative answer, with its reason: no project file or shared scheme to read, a
file no target lists, a file inside a local Swift package, a changed test plan, build setting file
or project file, or the same target name in two projects. ``none`` means the project proves that
no test target of the scheme depends on what changed.

Stdlib only; shipped into the project's checks directory with the other checks.
"""

from __future__ import annotations

import argparse
import json
import os
import plistlib
import posixpath
import re
import shlex
import subprocess
import sys
import xml.etree.ElementTree as ElementTree

sys.dont_write_bytecode = True

SKIP_DIRS = {".git", ".build", "build", "DerivedData", "Pods", "Carthage", "node_modules", ".swiftpm", "vendor"}
SEARCH_DEPTH = 4
TEST_TYPES = {"com.apple.product-type.bundle.unit-test": "unit", "com.apple.product-type.bundle.ui-testing": "ui"}
# A change to one of these can alter what every target builds or which tests the scheme runs.
SHARED_SUFFIXES = (".xctestplan", ".xcconfig", ".xcscheme", ".pbxproj", ".entitlements", ".xcworkspacedata")
SHARED_NAMES = ("project.yml", "project.yaml", "Package.swift", "Package.resolved", "Podfile", "Podfile.lock", "Cartfile",
                "Cartfile.resolved", "Info.plist")
TOKEN = re.compile(r'\s+|/\*.*?\*/|//[^\n]*|([{}()=;,])|"((?:[^"\\]|\\.)*)"|<([0-9a-fA-F\s]*)>|([^\s{}()=;,"<>]+)', re.S)
TEST_CLASS = re.compile(r"^[ \t]*(?:@\w+(?:\([^)\n]*\))?[ \t]+)*(?:(?:final|public|internal|open|private|fileprivate)[ \t]+)*"
                        r"class[ \t]+(\w+)[ \t]*:[^{\n]*\bXCTestCase\b", re.M)
TEST_HOST_APP = re.compile(r"/([^/]+)\.app/")
IMPORT = re.compile(r"^[ \t]*(?:@\w+[ \t]+)*import[ \t]+(?:(?:struct|class|enum|protocol|typealias|func|let|var)[ \t]+)?(\w+)", re.M)


class Unreadable(Exception):
    """A project, scheme or test plan file that cannot be read as what it should be."""


# ---------------------------------------------------------------- the project file


def parse_openstep(text):
    """The value an old-style (OpenStep) property list holds: dicts, lists and strings."""
    tokens = []
    position = 0
    while position < len(text):
        match = TOKEN.match(text, position)
        if not match or match.end() == position:
            raise Unreadable(f"unexpected text at character {position}")
        position = match.end()
        mark, quoted, data, bare = match.groups()
        if mark:
            tokens.append((mark, None))
        elif quoted is not None:
            tokens.append(("s", re.sub(r"\\(.)", lambda found: {"n": "\n", "t": "\t"}.get(found.group(1), found.group(1)), quoted)))
        elif data is not None:
            tokens.append(("s", data))
        elif bare is not None:
            tokens.append(("s", bare))
    index = 0

    def value():
        nonlocal index
        if index >= len(tokens):
            raise Unreadable("the file ends inside a value")
        kind, text_value = tokens[index]
        index += 1
        if kind == "s":
            return text_value
        if kind == "{":
            table = {}
            while index < len(tokens) and tokens[index][0] != "}":
                key = value()
                if index >= len(tokens) or tokens[index][0] != "=":
                    raise Unreadable(f"no '=' after the key {key!r}")
                index += 1
                table[key] = value()
                if index < len(tokens) and tokens[index][0] == ";":
                    index += 1
            index += 1
            return table
        if kind == "(":
            items = []
            while index < len(tokens) and tokens[index][0] != ")":
                items.append(value())
                if index < len(tokens) and tokens[index][0] == ",":
                    index += 1
            index += 1
            return items
        raise Unreadable(f"unexpected '{kind}'")

    return value()


def read_plist(path):
    """A project.pbxproj as a dict, whichever of the three property-list forms it is written in."""
    try:
        with open(path, "rb") as handle:
            raw = handle.read()
    except OSError as error:
        raise Unreadable(str(error)) from error
    head = raw.lstrip()[:8]
    try:
        if head.startswith(b"<?xml") or head.startswith(b"bplist"):
            return plistlib.loads(raw)
        text = raw.decode("utf-8", "replace")
        if head.startswith(b"{") and '"objects"' in text[:4000] and re.match(r'\s*\{\s*"', text):
            return json.loads(text)
        return parse_openstep(text)
    except (ValueError, plistlib.InvalidFileException, RecursionError) as error:
        raise Unreadable(str(error)) from error


def clean(path):
    path = posixpath.normpath(path.replace(os.sep, "/"))
    return "" if path == "." else path


def listed(value):
    return value if isinstance(value, list) else []


class Project:
    """One ``.xcodeproj``: its targets, what each owns and depends on, and its local packages."""

    def __init__(self, pbxproj, root="."):
        self.root = os.path.abspath(root)
        self.pbxproj = clean(os.path.relpath(pbxproj, root))
        self.container = posixpath.dirname(posixpath.dirname(self.pbxproj))   # the folder that holds the .xcodeproj
        table = read_plist(pbxproj)
        if not isinstance(table, dict) or not isinstance(table.get("objects"), dict):
            raise Unreadable("it has no objects table")
        self.objects = table["objects"]
        self.root_object = self.objects.get(table.get("rootObject")) or {}
        self.base = clean(posixpath.join(self.container, self.root_object.get("projectDirPath") or ""))
        self.parent = {}
        for identifier, entry in self.objects.items():
            if isinstance(entry, dict):
                for child in listed(entry.get("children")):
                    self.parent[child] = identifier
        self.local_packages = self._local_packages(root)
        self.targets = self._targets()

    def path_of(self, identifier, seen=()):
        """The repository-relative path a file, folder or group reference names, or None outside the tree."""
        entry = self.objects.get(identifier)
        if not isinstance(entry, dict) or identifier in seen:
            return None
        tree, own = entry.get("sourceTree") or "<group>", entry.get("path")
        if tree == "SOURCE_ROOT":
            return clean(posixpath.join(self.base, own or ""))
        if tree == "<absolute>":
            relative = os.path.relpath(own, self.root) if own and os.path.isabs(own) else None
            return clean(relative) if relative and not relative.startswith("..") else None
        if tree != "<group>":
            return None   # a built product, the SDK, the developer folder
        above = self.parent.get(identifier)
        folder = self.base if above is None else self.path_of(above, seen + (identifier,))
        if folder is None:
            return None
        return clean(posixpath.join(folder, own)) if own else folder

    def _local_packages(self, root):
        found = set()
        for reference in listed(self.root_object.get("packageReferences")):
            entry = self.objects.get(reference) or {}
            if entry.get("isa") == "XCLocalSwiftPackageReference" and entry.get("relativePath"):
                found.add(clean(posixpath.join(self.base, entry["relativePath"])))
        for identifier, entry in self.objects.items():
            if isinstance(entry, dict) and entry.get("isa") == "PBXFileReference":
                path = self.path_of(identifier)
                if path and os.path.isfile(os.path.join(root, path, "Package.swift")):
                    found.add(path)
        return sorted(found)

    def _members(self, reference):
        """The paths one build-file reference stands for: itself, or a variant group's children."""
        entry = self.objects.get(reference) or {}
        if entry.get("isa") == "PBXVariantGroup":
            return [path for path in (self.path_of(child) for child in listed(entry.get("children"))) if path]
        path = self.path_of(reference)
        return [path] if path else []

    def _configurations(self, owner):
        configurations = self.objects.get(owner.get("buildConfigurationList")) or {}
        for identifier in listed(configurations.get("buildConfigurations")):
            configuration = self.objects.get(identifier) or {}
            if isinstance(configuration.get("buildSettings"), dict):
                yield configuration

    def _settings(self, target):
        for configuration in self._configurations(target):
            yield configuration["buildSettings"]

    def written(self, target, key, pattern):
        """The setting's value when the project file itself says it: on the target, else on the project
        when no build setting file stands between them. None when it is set elsewhere or not at all."""
        for owner in (target, self.root_object):
            configurations = list(self._configurations(owner))
            for configuration in configurations:
                value = configuration["buildSettings"].get(key)
                if isinstance(value, str) and re.fullmatch(pattern, value.strip()):
                    return value.strip()
            if any(configuration.get("baseConfigurationReference") for configuration in configurations):
                return None
        return None

    def _targets(self):
        entries = {identifier: entry for identifier, entry in self.objects.items()
                   if isinstance(entry, dict) and entry.get("isa") in ("PBXNativeTarget", "PBXAggregateTarget", "PBXLegacyTarget")}
        by_product = {entry.get("productReference"): entry.get("name") for entry in entries.values() if entry.get("productReference")}
        names = {entry.get("name") for entry in entries.values()}
        attributes = ((self.root_object.get("attributes") or {}).get("TargetAttributes")) or {}
        included = {}   # target id -> {folder: files of that folder the target takes although it does not list the folder}
        excluded = {}   # (target id, folder) -> files of the folder the target leaves out
        for identifier, entry in self.objects.items():
            if isinstance(entry, dict) and entry.get("isa") == "PBXFileSystemSynchronizedRootGroup":
                folder = self.path_of(identifier)
                for exception in listed(entry.get("exceptions")):
                    rule = self.objects.get(exception) or {}
                    if rule.get("isa") == "PBXFileSystemSynchronizedBuildFileExceptionSet" and folder is not None:
                        files = {clean(posixpath.join(folder, name)) for name in listed(rule.get("membershipExceptions"))}
                        excluded[(rule.get("target"), folder)] = files
                        included.setdefault(rule.get("target"), {})[folder] = files
        targets = []
        for identifier, entry in entries.items():
            kind = TEST_TYPES.get(entry.get("productType") or "")
            files, folders, deps = set(), [], set()
            for phase in listed(entry.get("buildPhases")):
                for build_file in listed((self.objects.get(phase) or {}).get("files")):
                    reference = (self.objects.get(build_file) or {}).get("fileRef")
                    if reference in by_product:
                        deps.add(by_product[reference])
                    elif reference:
                        files.update(self._members(reference))
            synchronized = set()
            for group in listed(entry.get("fileSystemSynchronizedGroups")):
                folder = self.path_of(group)
                if folder is not None:
                    synchronized.add(folder)
                    folders.append((folder, excluded.get((identifier, folder), set())))
            for folder, extra in included.get(identifier, {}).items():
                if folder not in synchronized:
                    files.update(extra)
            for dependency in listed(entry.get("dependencies")):
                link = self.objects.get(dependency) or {}
                named = (self.objects.get(link.get("target")) or {}).get("name") \
                    or (self.objects.get(link.get("targetProxy")) or {}).get("remoteInfo")
                if named:
                    deps.add(named)
            host = (self.objects.get((attributes.get(identifier) or {}).get("TestTargetID")) or {}).get("name")
            if host:
                deps.add(host)
            for settings in self._settings(entry):
                if isinstance(settings.get("TEST_TARGET_NAME"), str):
                    deps.add(settings["TEST_TARGET_NAME"])
                app = TEST_HOST_APP.search(settings.get("TEST_HOST") or "") if isinstance(settings.get("TEST_HOST"), str) else None
                if app and app.group(1) in names:
                    deps.add(app.group(1))
            packages = sorted((self.objects.get(product) or {}).get("productName") or "?"
                              for product in listed(entry.get("packageProductDependencies")))
            deps.discard(entry.get("name"))
            module = next((settings[key] for settings in self._settings(entry) for key in ("PRODUCT_MODULE_NAME", "PRODUCT_NAME")
                           if isinstance(settings.get(key), str) and "$" not in settings[key]), entry.get("name") or "")
            targets.append({"name": entry.get("name") or identifier, "type": "test" if kind else "library", "tests": kind,
                            "files": files, "folders": folders, "deps": sorted(deps), "packages": packages,
                            "project": self.pbxproj, "module": re.sub(r"\W", "_", module),
                            "ios": self.written(entry, "IPHONEOS_DEPLOYMENT_TARGET", r"\d+(\.\d+)*"),
                            "families": self.written(entry, "TARGETED_DEVICE_FAMILY", r"[12](\s*,\s*[12])*")})
        return targets


def owns(target, path):
    """True when the target's build phases list the path (or a folder holding it), or a synchronized folder holds it."""
    for member in target["files"]:
        if path == member or path.startswith(member + "/"):
            return True
    for folder, left_out in target["folders"]:
        inside = path.startswith(folder + "/") if folder else True
        if inside and path not in left_out:
            return True
    return False


def swift_files(root, target):
    """The Swift files the target owns that exist in the checkout."""
    found = set()
    for member in list(target["files"]) + [folder for folder, _left_out in target["folders"]]:
        full = os.path.join(root, member) if member else root
        if os.path.isfile(full) and member.endswith(".swift"):
            found.add(member)
        elif os.path.isdir(full):
            for folder, dirs, names in os.walk(full):
                dirs[:] = [name for name in dirs if name not in SKIP_DIRS]
                found.update(clean(os.path.relpath(os.path.join(folder, name), root)) for name in names if name.endswith(".swift"))
    return sorted(path for path in found if owns(target, path))


def imported_modules(root, target):
    names = set()
    for path in swift_files(root, target):
        try:
            with open(os.path.join(root, path), encoding="utf-8", errors="replace") as handle:
                names.update(IMPORT.findall(handle.read()))
        except OSError:
            continue
    return names


def project_files(root="."):
    """Every ``project.pbxproj`` in the tree, nearest the root first, dependency and build folders left out."""
    found = []
    for folder, dirs, _files in os.walk(root):
        depth = 0 if os.path.abspath(folder) == os.path.abspath(root) else os.path.relpath(folder, root).count(os.sep) + 1
        if folder.endswith(".xcodeproj"):
            dirs[:] = []
            if os.path.isfile(os.path.join(folder, "project.pbxproj")):
                found.append(os.path.join(folder, "project.pbxproj"))
            continue
        dirs[:] = sorted(name for name in dirs if name not in SKIP_DIRS and depth < SEARCH_DEPTH)
    return sorted(found, key=lambda path: (path.count(os.sep), path))


class Workspace:
    """Every project of the tree as one graph. ``problem`` says why no selection can rest on it."""

    def __init__(self, root="."):
        self.root, self.projects, self.targets, self.problem = root, [], [], None
        paths = project_files(root)
        if not paths:
            self.problem = "no .xcodeproj with a project.pbxproj was found in this checkout"
            return
        for path in paths:
            try:
                self.projects.append(Project(path, root))
            except Unreadable as error:
                self.problem = f"{clean(os.path.relpath(path, root))} could not be read ({error})"
                return
        seen = {}
        for project in self.projects:
            for target in project.targets:
                if target["name"] in seen:
                    self.problem = (f"two projects define a target named {target['name']} "
                                    f"({seen[target['name']]} and {project.pbxproj}), so a target name alone names neither")
                    return
                seen[target["name"]] = project.pbxproj
                self.targets.append(target)
        modules = {target["module"]: target["name"] for target in self.targets if target["type"] != "test" and target["module"]}
        for target in self.targets:
            imports = {modules[name] for name in imported_modules(root, target) if name in modules} - {target["name"]}
            target["deps"] = sorted(set(target["deps"]) | imports)

    def local_package_of(self, path):
        for project in self.projects:
            for folder in project.local_packages:
                if path == folder or path.startswith(folder + "/"):
                    return folder
        return None

    def owners(self, path):
        return [target for target in self.targets if owns(target, path)]

    def affected(self, names):
        """The named targets and every target that depends on one of them, however far."""
        dependents = {}
        for target in self.targets:
            for dependency in target["deps"]:
                dependents.setdefault(dependency, set()).add(target["name"])
        seen, queue = set(), list(names)
        while queue:
            name = queue.pop()
            if name not in seen:
                seen.add(name)
                queue.extend(dependents.get(name, ()))
        return seen


# ---------------------------------------------------------------- the scheme


def scheme_file(root, scheme):
    """The scheme's file: a shared one first, then one this user saved in a project or workspace."""
    shared, personal = [], []
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(name for name in dirs if name not in SKIP_DIRS)
        if scheme + ".xcscheme" in files and os.path.basename(folder) == "xcschemes":
            (shared if "xcshareddata" in folder.split(os.sep) else personal).append(os.path.join(folder, scheme + ".xcscheme"))
    ordered = sorted(shared, key=lambda path: (path.count(os.sep), path)) + sorted(personal)
    return ordered[0] if ordered else None


def scheme_tests(root, scheme):
    """``(enabled test target names, where that was read)``; raises Unreadable when the scheme proves nothing."""
    path = scheme_file(root, scheme)
    if not path:
        raise Unreadable(f"the scheme {scheme} has no .xcscheme file in this checkout (share the scheme in Xcode: "
                         "Product, Scheme, Manage Schemes, Shared)")
    shown = clean(os.path.relpath(path, root))
    try:
        action = ElementTree.parse(path).getroot().find("TestAction")
    except (ElementTree.ParseError, OSError) as error:
        raise Unreadable(f"{shown} could not be read ({error})") from error
    if action is None:
        raise Unreadable(f"{shown} has no test action")
    plans = action.findall("./TestPlans/TestPlanReference")
    if plans:
        chosen = next((plan for plan in plans if plan.get("default") == "YES"), plans[0])
        reference = chosen.get("reference") or ""
        container = path.split(os.sep + "xcshareddata" + os.sep)[0].split(os.sep + "xcuserdata" + os.sep)[0]
        plan_path = os.path.normpath(os.path.join(os.path.dirname(container), reference.split(":", 1)[-1]))
        plan_shown = clean(os.path.relpath(plan_path, root))
        try:
            with open(plan_path, encoding="utf-8") as handle:
                plan = json.load(handle)
            names = {entry["target"]["name"] for entry in plan.get("testTargets", []) if entry.get("enabled", True) is not False}
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise Unreadable(f"the test plan {plan_shown} could not be read ({error})") from error
        return names, f"the test plan {plan_shown}"
    names = set()
    for testable in action.findall("./Testables/TestableReference"):
        reference = testable.find("BuildableReference")
        if reference is not None and testable.get("skipped") != "YES" and reference.get("BlueprintName"):
            names.add(reference.get("BlueprintName"))
    return names, shown


def ios_requirements(root, scheme=None):
    """``(deployment target, device families)`` of what the scheme's tests build: the highest
    ``IPHONEOS_DEPLOYMENT_TARGET`` the project file writes as a number (a tuple, or None) and the
    device families every such target is built for (``{"iPhone", "iPad"}``, or None). A value set
    in a build setting file or through another setting is not read, and counts as not said."""
    workspace = Workspace(root)
    if workspace.problem:
        raise Unreadable(workspace.problem)
    targets = workspace.targets
    try:
        in_scheme = scheme_tests(root, scheme)[0] if scheme else set()
    except Unreadable:
        in_scheme = set()
    if in_scheme:
        by_name = {target["name"]: target for target in targets}
        wanted, queue = set(), list(in_scheme)
        while queue:
            name = queue.pop()
            if name not in wanted:
                wanted.add(name)
                queue.extend((by_name.get(name) or {}).get("deps", ()))
        targets = [target for target in targets if target["name"] in wanted]
    minimum, families = None, None
    for target in targets:
        if target["ios"]:
            found = tuple(int(part) for part in target["ios"].split("."))
            minimum = found if minimum is None or found > minimum else minimum
        if target["families"]:
            named = {{"1": "iPhone", "2": "iPad"}[part.strip()] for part in target["families"].split(",")}
            families = named if families is None else (families & named) or families
    return minimum, families


# ---------------------------------------------------------------- the selection


def shared_infrastructure(path):
    name = posixpath.basename(path)
    return name in SHARED_NAMES or name.endswith(SHARED_SUFFIXES) or ".xcodeproj/" in path or ".xcworkspace/" in path


def declared_test_classes(root, path):
    """The XCTestCase classes a file declares itself, or [] when it declares none this reader can prove."""
    try:
        with open(os.path.join(root, path), encoding="utf-8", errors="replace") as handle:
            return TEST_CLASS.findall(handle.read())
    except OSError:
        return []


class Selection:
    def __init__(self, kind, reason, identifiers=(), targets=(), notes=()):
        self.kind, self.reason = kind, reason
        self.identifiers, self.targets, self.notes = list(identifiers), list(targets), list(notes)

    def to_sh(self):
        return "\n".join([f"xcode_select={self.kind}", f"xcode_select_reason={shlex.quote(self.reason)}",
                          f"xcode_select_targets={shlex.quote(' '.join(self.targets))}",
                          f"xcode_select_notes={shlex.quote(' '.join(self.notes))}"]) + "\n"


def select(root, scheme, paths, workspace=None):
    """The Selection for the changed code paths: narrow only as far as the project proves."""
    workspace = workspace or Workspace(root)

    def whole(why):
        return Selection("whole", f"the whole scheme: {why}")

    if workspace.problem:
        return whole(workspace.problem)
    paths = sorted({clean(path) for path in paths if path.strip()})
    if not paths:
        return Selection("none", "no code path changed")
    changed, test_only_ids, narrow = set(), {}, True
    for path in paths:
        if shared_infrastructure(path):
            return whole(f"{path} is project configuration that any target can depend on")
        package = workspace.local_package_of(path)
        if package:
            return whole(f"{path} is inside the local Swift package {package}, and the project file does not say "
                         "which targets its change reaches")
        owners = workspace.owners(path)
        if not owners:
            return whole(f"{path} is listed in no target of the project, so nothing proves which tests it reaches")
        changed.update(target["name"] for target in owners)
        classes = declared_test_classes(root, path) if all(target["type"] == "test" for target in owners) else []
        if classes:
            for target in owners:
                test_only_ids.setdefault(target["name"], set()).update(classes)
        else:
            narrow = False   # a source file, or a test file with no XCTestCase of its own (a helper, a base class)
    by_name = {target["name"]: target for target in workspace.targets}
    needed = sorted(name for name in workspace.affected(changed) if name in by_name and by_name[name]["type"] == "test")
    try:
        in_scheme, read_from = scheme_tests(root, scheme)
    except Unreadable as error:
        return whole(str(error))
    chosen = [name for name in needed if name in in_scheme]
    notes = [f"{name} depends on the change and is not run by {read_from}." for name in needed if name not in in_scheme]
    where = f"{len(paths)} changed file(s) in {', '.join(sorted(changed))}"
    if not chosen:
        return Selection("none", f"no test target run by {read_from} depends on what changed ({where})", notes=notes)
    if narrow:
        identifiers = [f"-only-testing:{name}/{each}" for name in chosen for each in sorted(test_only_ids.get(name, ()))]
        return Selection("selected", f"{where}, all test files: the test classes they declare", identifiers, chosen, notes)
    return Selection("selected", f"{where}; the test targets that depend on them: {', '.join(chosen)}",
                     [f"-only-testing:{name}" for name in chosen], chosen, notes)


# ---------------------------------------------------------------- did the tests run


def number_in(table, *names):
    for name in names:
        value = table.get(name) if isinstance(table, dict) else None
        if isinstance(value, dict):
            value = value.get("_value")
        try:
            if value is not None:
                return int(value)
        except (TypeError, ValueError):
            continue
    return None


def executed_from_summary(table):
    """Tests that ran, from ``xcresulttool get test-results summary``: every counted test but the skipped ones."""
    total = number_in(table, "totalTestCount")
    if total is not None:
        return max(0, total - (number_in(table, "skippedTests") or 0))
    passed, failed = number_in(table, "passedTests"), number_in(table, "failedTests")
    if passed is None and failed is None:
        return None
    return (passed or 0) + (failed or 0) + (number_in(table, "expectedFailures") or 0)


def executed_from_legacy(table):
    """The same from the older ``xcresulttool get --format json`` object: its metrics' testsCount."""
    metrics = table.get("metrics") if isinstance(table, dict) else None
    if not isinstance(metrics, dict):
        return None
    total = number_in(metrics, "testsCount")
    if total is None:
        # A bundle with metrics and no testsCount key recorded no test at all.
        return 0 if "_type" in metrics or metrics == {} else None
    return max(0, total - (number_in(metrics, "testsSkippedCount") or 0))


def ran(bundle):
    """How many tests the result bundle says ran, or None when no reader of this Xcode can tell."""
    readers = ((["xcrun", "xcresulttool", "get", "test-results", "summary", "--path", bundle], executed_from_summary),
               (["xcrun", "xcresulttool", "get", "object", "--legacy", "--format", "json", "--path", bundle], executed_from_legacy),
               (["xcrun", "xcresulttool", "get", "--format", "json", "--path", bundle], executed_from_legacy))
    for command, reader in readers:
        try:
            done = subprocess.run(command, capture_output=True, text=True, timeout=120)
            count = reader(json.loads(done.stdout)) if done.returncode == 0 else None
        except (OSError, ValueError, subprocess.TimeoutExpired):
            count = None
        if count is not None:
            return count
    return None


XCTEST_COUNT = re.compile(r"Executed (\d+) tests?, with")
SWIFT_TESTING_COUNT = re.compile(r"Test run with (\d+) tests?")


def counted(text):
    """How many tests ``swift test`` output says ran, or None when it carries no count line.
    XCTest prints its total once per nesting level, so its largest number is the total; Swift
    Testing prints one line."""
    xctest = [int(number) for number in XCTEST_COUNT.findall(text)]
    testing = [int(number) for number in SWIFT_TESTING_COUNT.findall(text)]
    if not xctest and not testing:
        return None
    return max(xctest, default=0) + max(testing, default=0)


# ---------------------------------------------------------------- describe


def describe(root, scheme=None):
    """What the project files say, as lines for a person. Reads only."""
    workspace = Workspace(root)
    if workspace.problem and not workspace.projects:
        return [f"xcode: {workspace.problem}", "xcode: every test run takes the whole scheme until a project file can be read."]
    lines = []
    for project in workspace.projects:
        lines.append(f"project {project.pbxproj}")
        for target in sorted(project.targets, key=lambda each: each["name"]):
            kind = {"unit": "unit tests", "ui": "UI tests"}.get(target["tests"], "code")
            sources = len(target["files"]) + len(target["folders"])
            lines.append(f"  target {target['name']} ({kind}; {sources} listed file(s) or folder(s))"
                         + (f"; depends on {', '.join(target['deps'])}" if target["deps"] else "")
                         + (f"; package products {', '.join(target['packages'])}" if target["packages"] else ""))
        for folder in project.local_packages:
            lines.append(f"  local Swift package {folder}: a change inside it runs the whole scheme")
    if workspace.problem:
        lines.append(f"xcode: {workspace.problem}. Every test run takes the whole scheme.")
        return lines
    tests = sorted(target["name"] for target in workspace.targets if target["type"] == "test")
    lines.append(f"test targets: {', '.join(tests) or 'none'}")
    if scheme:
        try:
            in_scheme, read_from = scheme_tests(root, scheme)
            lines.append(f"scheme {scheme} runs: {', '.join(sorted(in_scheme)) or 'no test target'} (from {read_from})")
            for name in tests:
                if name not in in_scheme:
                    lines.append(f"  {name} is not run by this scheme; a change it depends on does not select it")
        except Unreadable as error:
            lines.append(f"scheme {scheme}: {error}. Every test run takes the whole scheme.")
    else:
        lines.append("scheme: pass --scheme NAME to see which test targets it runs")
    unowned = sorted(target["name"] for target in workspace.targets if target["type"] != "test"
                     and not any(target["name"] in other["deps"] for other in workspace.targets if other["type"] == "test"))
    if tests and unowned:
        lines.append(f"no test target depends on: {', '.join(unowned)}. A change there selects no test.")
    return lines


# ---------------------------------------------------------------- the command line


def main(argv=None):
    parser = argparse.ArgumentParser(prog="xcode_graph.py", description="What an Xcode project proves about a change's tests.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("describe").add_argument("--scheme")
    chooser = sub.add_parser("select")
    chooser.add_argument("--scheme", required=True)
    chooser.add_argument("--paths-from", required=True)
    chooser.add_argument("--to", required=True)
    sub.add_parser("ran").add_argument("--bundle", required=True)
    sub.add_parser("counted")
    args = parser.parse_args(argv)
    if args.command == "describe":
        print("\n".join(describe(".", args.scheme)))
        return 0
    if args.command == "ran":
        count = ran(args.bundle)
        if count is None:
            return 1
        print(count)
        return 0
    if args.command == "counted":
        count = counted(sys.stdin.read())
        if count is None:
            return 1
        print(count)
        return 0
    with open(args.paths_from, encoding="utf-8") as handle:
        paths = [line.strip() for line in handle if line.strip()]
    chosen = select(".", args.scheme, paths)
    with open(args.to, "w", encoding="utf-8") as handle:
        handle.write("".join(line + "\n" for line in chosen.identifiers))
    sys.stdout.write(chosen.to_sh())
    return 0


if __name__ == "__main__":
    sys.exit(main())
