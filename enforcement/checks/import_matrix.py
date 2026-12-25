#!/usr/bin/env python3
"""The module check: imports between a project's modules follow the module rules (MOD, A-2,
Python's ARCH-2). check_rules.py runs it as the tree-scope built-in ``import-matrix``.

The model, one for every platform (docs/research/modular-architecture.md has the sources):

  - a module or interface has a front door, its designed public interface, and other modules
    come in only through it (web and React Native: the module folder's ``index`` or ``server``
    entry, or what a workspace package's package.json exports; Python: the package itself,
    never a submodule or an underscore name; Swift and Kotlin: the compiler's access control,
    plus the next rule). On web and React Native this includes shared modules. Conventional
    loose source folders such as src/components have no entry restriction unless declared;
  - one implementation never imports another implementation: where a module has an interface
    (a Swift ``<Name>Interface`` target, a Gradle ``api``/``public`` module beside ``impl``),
    only the app imports the implementation;
  - no cycles between modules (searched on web, React Native and Python; SwiftPM and Gradle
    refuse a cycle at build time);
  - the app is the composition root: it may import any module and wire implementations in,
    and nothing imports the app;
  - shared modules (design system, theme, utilities, common strings, data behind its own
    interface) never import a feature module, an interface of one, or the app.

Module KINDS: ``app``, ``module``, ``interface``, ``shared``. They come from the state dir's
``module-kinds.json`` when the project wrote one, else from the conventions below. Version 2:

    {"version": 2, "app": [...], "module": [...], "interface": [...], "shared": [...]}

An entry with a ``/`` or a ``*`` is a folder pattern (``src/modules/*`` makes each folder one
level below ``src/modules`` a module); any other entry is a module name (a Swift target, a
Gradle module's path or last segment, a Python package). A version-1 file (``app``,
``feature``, ``shared``) is still read, ``feature`` as ``module``; adopt.py rewrites it.

WHICH layout is walked is the project's platform:
  - iOS and macOS: every Swift package target (``<anything>/Sources/<Target>/``; legacy
    ``Modules/<M>/Sources/<file>`` is one module ``M``), and every Xcode project's source
    folders (beside a ``*.xcodeproj``, an XcodeGen ``project.yml`` or a Tuist ``Project.swift``):
    an app or extension target's folder is the app, a framework target's folder a module;
  - Android: every Gradle module (``<path>/src/main/{kotlin,java}``), named by its path
    (``feature/foo/impl``), imports resolved by declared package and type name;
  - React Native and web: module roots by the kinds file, else by convention (each folder
    directly under a ``modules`` or ``features`` folder, each workspace package, legacy
    ``Modules/<M>``); the route tree (``app/``, ``pages/``, ``src/app``, ``src/pages``), every
    ``apps/*`` workspace and the files in a package's root or ``src/`` root are the app; folders
    such as ``lib``, ``components`` and ``ui`` are shared. Relative imports, tsconfig ``paths``
    aliases (``@/…``) and workspace package names are all resolved to files;
  - Python: the packages under ``src/``, else at the root: ONE package is the project package,
    whose subpackages are the modules and whose root files are the app; SEVERAL packages side
    by side are each a module. Imports are read with ``ast``.
Tests, generated trees and dependencies are never product code. The files walked are the ones the
rules scanner lists (``check_rules.project_files``: git's list), so what git ignores is never a module.

A project with no feature module (no ``module`` or ``interface`` kind) is not judged: it gets
``modules_advisory(platform)``, the advisory shown on every push (``no-modules``), never a refusal.

Usage: import_matrix.py [--platform <name>] [--advisory | --inventory]   (run from the repository root;
       the platform also comes from COAST_STANDARDS_PLATFORM)
"""
import argparse
import ast
import collections
import fnmatch
import json
import os
import re
import sys

sys.dont_write_bytecode = True   # the project's tree stays clean: no __pycache__ beside the checks
import layout as _layout  # noqa: E402 — the state dir's name comes from the layout table

KINDS_FILE = _layout.load().state_file("module-kinds.json")
KINDS = ("app", "module", "interface", "shared")
KINDS_VERSION = 2
RESEARCH = "docs/research/modular-architecture.md"

# Names the conventions read as shared lower modules (compared lower-case, without - and _).
SHARED_NAMES = {"domain", "data", "designsystem", "strings", "appfoundation", "shared", "sharedui", "theme",
                "utilities", "utils", "common", "core", "ui", "lib", "libraries", "components", "hooks", "styles",
                "i18n", "locales", "types", "config", "model", "models", "network", "database", "testing"}
GRADLE_INTERFACE_SEGMENTS = ("api", "public", "interface")
GRADLE_IMPLEMENTATION_SEGMENTS = {"impl", "impl-real", "impl-fake", "real", "fake", "implementation"}
NODE_MODULE_PARENTS = {"modules", "features"}
NODE_SHARED_NAMES = SHARED_NAMES | {"persistence"}
NODE_APP_FOLDERS = ("app", "pages", "src/app", "src/pages")
NODE_SHARED_FOLDERS = ("lib", "shared", "components", "ui", "utils", "hooks", "styles", "theme", "i18n",
                       "locales", "strings", "types", "config", "design-system", "designsystem")
NODE_EXTENSIONS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts")
NODE_ENTRY_FIELDS = ("source", "module", "main", "react-native", "types")
NODE_FRONT_DOOR_STEMS = ("index", "server", "index.server")
NODE_ROOT_NAME = "the root files"
DECLARATION_WORDS = {"struct", "class", "enum", "protocol", "typealias", "func", "let", "var"}
HEAVY_DIRECTORIES = {".git", ".gradle", "node_modules", ".build", "intermediates",
                     "Pods", ".idea", "DerivedData", "caches", "tmp", ".next", ".expo", ".turbo",
                     ".venv", "venv", "__pycache__", ".tox", ".mypy_cache", ".ruff_cache", "site-packages", ".eggs"}
PYTHON_TEST_DIRECTORIES = {"tests", "test"}
NODE_TEST_DIRECTORIES = {"__tests__", "__mocks__", "e2e", "tests", "test"}

LAYOUT_OF_PLATFORM = {"ios": "swift", "macos": "swift", "android": "gradle",
                      "react-native": "node", "web": "node", "python": "python"}
# The layouts whose build refuses a cycle between modules: the check does not search them.
BUILD_REFUSES_CYCLES = {"swift", "gradle"}
# These kinds activate the check. Node shared modules also have front doors once it is active.
FRONT_DOOR_KINDS = {"module", "interface"}


def squashed(name):
    return re.sub(r"[-_]", "", name.lower())


def is_pattern(entry):
    return "/" in entry or "*" in entry


def folder_matches(folder, pattern):
    """True when a folder matches a folder pattern segment by segment (``*`` never crosses a ``/``)."""
    folder_parts, pattern_parts = folder.strip("/").split("/"), pattern.strip("/").split("/")
    return len(folder_parts) == len(pattern_parts) and all(
        fnmatch.fnmatchcase(f, p) for f, p in zip(folder_parts, pattern_parts))


# ---------------------------------------------------------------- the kinds file

def read_kinds_file(path=None):
    """{kind: [entries]} from the state dir's module-kinds.json, version 1 read as version 2;
    {} when there is none. Raises ValueError for a file that is not a JSON object."""
    path = path or KINDS_FILE
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as handle:
        declared = json.load(handle)
    if not isinstance(declared, dict):
        raise ValueError(f"{path} is not a JSON object")
    return migrated(declared)


def migrated(declared):
    """A kinds table in the version-2 shape: ``feature`` (version 1) becomes ``module``."""
    table = {"version": KINDS_VERSION}
    if "storage" in declared:
        # An optional additional restriction, never a waiver of a screen or import check.
        storage = declared["storage"]
        if not isinstance(storage, list) or not all(isinstance(e, str) and re.fullmatch(r"[\w.-]+", e)
                                                   for e in storage):
            raise ValueError(f"{KINDS_FILE}: storage must list exact Swift target names")
        table["storage"] = storage
    for kind in KINDS:
        entries = [e for e in declared.get(kind) or [] if isinstance(e, str)]
        if kind == "module":
            entries += [e for e in declared.get("feature") or [] if isinstance(e, str) and e not in entries]
        table[kind] = entries
    return table


def declared_kind(table, name, path=None):
    """The kind the kinds file gives a module by its name, its path or a folder pattern; None."""
    for kind in KINDS:
        for entry in table.get(kind, []):
            if is_pattern(entry):
                if path is not None and folder_matches(path, entry):
                    return kind
            elif entry == name or (path is not None and entry in (path, path.rsplit("/", 1)[-1])):
                return kind
    return None


# ---------------------------------------------------------------- the import readers, per language

def string_opener(text, i):
    """If text[i:] opens a Swift string literal, return (closing delimiter,
    opener length, escape prefix). Covers plain "…", multiline \"\"\"…\"\"\",
    and raw #"…"#/#\"\"\"…\"\"\"# forms — in a raw string the escape is
    backslash-hashes, and the closing delimiter carries the hashes."""
    j = i
    hashes = 0
    while j < len(text) and text[j] == "#":
        hashes += 1
        j += 1
    if j >= len(text) or text[j] != '"':
        return None
    if text.startswith('"""', j):
        return ('"""' + "#" * hashes, (j - i) + 3, "\\" + "#" * hashes)
    return ('"' + "#" * hashes, (j - i) + 1, "\\" + "#" * hashes)


def strip_comments(text, *, keep_paths=False):
    """Swift text with comments removed. A character scan, not a regex: string literals are
    tracked (plain, multiline and raw), and Swift's nested block comments close where Swift
    closes them. Newlines survive so nothing shifts lines. Only the manifest reader keeps
    plain path literals. Other strings cannot inject declarations or example imports."""
    out = []
    i, n = 0, len(text)
    depth = 0
    in_line = False
    closing = None
    escape = "\\"
    while i < n:
        c = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if in_line:
            if c == "\n":
                in_line = False
                out.append(c)
            i += 1
        elif depth:
            if c == "/" and nxt == "*":
                depth += 1
                i += 2
            elif c == "*" and nxt == "/":
                depth -= 1
                i += 2
            else:
                if c == "\n":
                    out.append(c)
                i += 1
        elif closing is not None:
            if text.startswith(escape, i):
                i += len(escape) + 1
            elif text.startswith(closing, i):
                literal = text[begin:i] if keep_paths and plain else ""
                out.append('"' + (literal if re.fullmatch(r"[a-zA-Z0-9_./-]+", literal) else "") + '"')
                i += len(closing)
                closing = None
            else:
                if c == "\n":
                    out.append(c)
                i += 1
        elif (c == '"' or c == "#") and string_opener(text, i):
            closing, opener_len, escape = string_opener(text, i)
            plain = opener_len == 1
            i += opener_len
            begin = i
        elif c == "/" and nxt == "/":
            in_line = True
            i += 2
        elif c == "/" and nxt == "*":
            depth = 1
            i += 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def imports_in(text):
    """Swift: `import X`, `@testable import X`, `import struct X.Y` — every statement on a line."""
    found = []
    for raw in strip_comments(text).split("\n"):
        for statement in raw.split(";"):
            line = statement.strip()
            if not (line.startswith("import ") or " import " in line):
                continue
            words = [w for w in line.split(" ") if w]
            if "import" not in words:
                continue
            at = words.index("import")
            rest = [w for w in words[at + 1:] if w not in DECLARATION_WORDS]
            if not rest:
                continue
            found.append(rest[0].split(".")[0])
    return found


KOTLIN_DECLARATION = re.compile(
    r"^\s*(?:(?:public|internal|private|protected|data|sealed|abstract|open|enum|annotation|value|inline|"
    r"expect|actual|final|static)\s+)*(?:class|interface|object|typealias|fun|record)\s+(?:<[^>]*>\s*)?"
    r"(?:[\w.]+\.)?([A-Za-z_]\w*)", re.M)


def kotlin_read(text):
    """(declared package, [imports]) — Kotlin and Java."""
    package = None
    imports = []
    for raw in text.split("\n"):
        line = raw.strip()
        if line.startswith("package "):
            package = line[8:].strip(" ;")
        elif line.startswith("import "):
            name = line[7:].strip(" ;")
            if name.startswith("static "):
                name = name[7:]
            if " as " in name:
                name = name.split(" as ")[0]
            imports.append(name.strip())
    return package, imports


def kotlin_declarations(text):
    """The top-level type and function names a Kotlin or Java file declares."""
    return set(KOTLIN_DECLARATION.findall(text))


# Read complete tokens before looking for imports. A code sample inside a comment or
# string must never count as the marker protecting a Next.js server entry.
TS_TOKEN = re.compile(
    r"""//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'"""
    r"""|`(?:\\[\s\S]|[^`\\])*`|[\w$]+|[^\s]""")


def type_only_clause(clause):
    """An explicit 'type' clause, or a named list made up entirely of type specifiers."""
    if clause[0] == "type" and len(clause) > 1 and clause[1] != ",":
        return True
    if clause[0] != "{" or clause[-1] != "}":
        return False
    names = [name.strip().split() for name in " ".join(clause[1:-1]).split(",") if name.strip()]
    return bool(names) and all(len(parts) > 1 and parts[0] == "type" and parts[1] != "as" for parts in names)


def typescript_dependencies(text, *, include_types=True):
    """Yield (specifier, bare import) for each literal dependency in source order."""
    if not any(word in text for word in ("import", "export", "require")):
        return
    tokens = [token for token in TS_TOKEN.findall(text) if not token.startswith(("//", "/*"))]
    tokens.extend(["", "", ""])  # look ahead through the closing parenthesis of import("…")
    for index, word in enumerate(tokens):
        if word not in ("import", "export", "require") or tokens[index - 1] == ".":
            continue
        first = tokens[index + 1]
        if first == "(" and word != "export":
            spec = tokens[index + 2]
            if len(spec) > 2 and spec[0] in "\"'`" and "${" not in spec and tokens[index + 3] in (")", ","):
                yield spec[1:-1], False
        elif word == "import" and len(first) > 2 and first[0] in "\"'":
            yield first[1:-1], True
        elif word in ("import", "export") and first:
            # Stop at punctuation outside the grammar of an import/export clause.
            pos = index + 1
            while tokens[pos] and (tokens[pos][0].isalnum() or tokens[pos][0] in "_$" or
                                   tokens[pos] in ("{", "}", ",", "*")):
                if tokens[pos] == "from" and len(tokens[pos + 1]) > 2 and tokens[pos + 1][0] in "\"'":
                    clause = tokens[index + 1:pos]
                    if clause and (include_types or not type_only_clause(clause)):
                        yield tokens[pos + 1][1:-1], False
                    break
                if pos > index + 1 and tokens[pos] in ("import", "export"):
                    break
                pos += 1


def typescript_imports(text, *, include_types=True):
    """The module and route checks read the same literal imports and re-exports."""
    return [name for name, _ in typescript_dependencies(text, include_types=include_types)]


def python_read(text, package, project_names):
    """(foreign top-level names, project imports) for one Python file. Every import is made
    absolute — a relative one from `package`, the file's own dotted package as parts — and
    split: a name outside the project's packages (`project_names`) is foreign; one inside is a
    project import, as parts. `from pkg import billing` names the subpackage through its alias,
    so each alias is a candidate too. A file that does not parse has no imports."""
    foreign = []
    own = []
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return foreign, own
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            candidates = [alias.name.split(".") for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = list(package[:max(0, len(package) - (node.level - 1))])
            else:
                base = []
            base = base + (node.module.split(".") if node.module else [])
            candidates = [base] + [base + [alias.name] for alias in node.names if alias.name != "*"]
        else:
            continue
        for parts in candidates:
            if len(parts) > 1 and parts[0] == "src" and parts[1] in project_names:
                parts = parts[1:]
            if not parts:
                continue
            if parts[0] in project_names:
                own.append(parts)
            else:
                foreign.append(parts[0])
    return foreign, own


# ---------------------------------------------------------------- the walk

class Module:
    """One module: its name (what the messages say), kind, root folder, the files it holds,
    its front door files (web and React Native), and the interface other modules must import
    instead of it, when it is an implementation (Swift and Gradle)."""

    def __init__(self, name, kind, root):
        self.name, self.kind, self.root = name, kind, root
        self.files = []
        self.front_doors = None  # unrestricted; an empty set means a module has no public entry
        self.interface = None

    @property
    def is_implementation(self):
        return self.interface is not None


def listed(files):
    """The project's files, as repository-relative paths: the caller's listing, else the rules
    scanner's own. Both are git's list, so what git ignores (build output, dependency checkouts)
    is never read as the project's modules, whatever its folder is called."""
    if files is None:
        import check_rules  # beside this file — the one listing of a project's files
        files = check_rules.project_files()
    return files


def walk_order(path):
    """Sort key: a folder's files before its subfolders, each by name — the order of a top-down walk."""
    parts = path.split("/")
    return [(1, part) for part in parts[:-1]] + [(0, parts[-1])]


def source_files(files, extensions, skip_dir):
    """The listed files with one of the extensions, outside HEAVY_DIRECTORIES and the folders
    ``skip_dir`` refuses (it is given a folder's path parts)."""
    found = []
    for path in files:
        parts = path.split("/")
        if path.endswith(extensions) and not any(parts[index] in HEAVY_DIRECTORIES or skip_dir(parts[:index + 1])
                                                 for index in range(len(parts) - 1)):
            found.append(path)
    return sorted(found, key=walk_order)


def read_text(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return ""


def joined(*parts):
    return "/".join(p for p in parts if p)


# ---- Swift

def swift_source_targets(files):
    """Recognize SwiftPM targets that own a whole Modules/<name>/Sources directory.

    A conventional package with separate targets immediately below Sources still uses the
    directory convention. Reading manifests as text keeps discovery offline.
    """
    targets = {}
    for path in files:
        if os.path.basename(path) != "Package.swift":
            continue
        manifest = strip_comments(read_text(path), keep_paths=True)
        for target in re.split(r"\.(?:target|executableTarget)\s*\(", manifest)[1:]:
            name = re.match(r'\s*name\s*:\s*"([\w.-]+)"', target)
            root = re.search(r'\bpath\s*:\s*"(?:\./)?(Modules/[\w.-]+/Sources)/?"', target)
            if name and root and root[1].split("/")[1] == name[1]:
                targets[joined(os.path.dirname(path), root[1])] = name[1]
    return targets


def swift_location(parts, app_folders, targets=None):
    """(module name, root) of a Swift file, or None: a package target, else an app folder."""
    if any(p.endswith("Tests") for p in parts[:-1]):
        return None
    for index in range(len(parts) - 2, -1, -1):
        if parts[index] != "Sources":
            continue
        root = "/".join(parts[:index + 1])
        if targets and root in targets:
            return targets[root], root
        if index + 2 < len(parts):
            return parts[index + 1], "/".join(parts[:index + 2])
        if index >= 1:   # legacy: Modules/<M>/Sources/<file> is one module M
            return parts[index - 1], "/".join(parts[:index + 1])
        return None
    for folder in app_folders:
        if parts[:len(folder)] == folder and len(parts) > len(folder):
            return folder[-1], "/".join(folder)
    return None


PBX_TARGET = re.compile(r"isa = PBXNativeTarget;.*?name = \"?([^\";]+)\"?;.*?productType = \"([^\"]+)\";", re.S)
TUIST_TARGET = re.compile(r"name:\s*\"([^\"]+)\".*?product:\s*\.(\w+)", re.S)
XCODE_PROJECT_FILES = ("project.yml", "project.yaml", "Project.swift")


def xcode_target_kinds(folder, names):
    """{target name: kind} an Xcode project declares, read from its ``project.pbxproj``, an XcodeGen
    ``project.yml`` or a Tuist ``Project.swift`` (``names``: the ones the folder holds): an
    application or extension is ``app``, a framework or library is ``module``; test bundles are left out."""
    def kind_of(product):
        product = product.lower()
        if "test" in product:
            return None
        if any(word in product for word in ("framework", "library", "bundle.static", "staticlibrary", "dynamiclibrary")):
            return "module"
        return "app"
    kinds = {}
    for name in sorted(names):
        path = joined(folder, name)
        if name.endswith(".xcodeproj"):
            for target, product in PBX_TARGET.findall(read_text(joined(path, "project.pbxproj"))):
                kinds[target.strip()] = kind_of(product)
        elif name in ("project.yml", "project.yaml"):
            in_targets, current = False, None
            for line in read_text(path).splitlines():
                if re.match(r"^targets:\s*$", line):
                    in_targets = True
                elif in_targets and re.match(r"^\S", line):
                    in_targets = False
                elif in_targets and re.match(r"^  [\w.-]+:\s*$", line):
                    current = line.strip().rstrip(":")
                    kinds[current] = "app"
                elif in_targets and current and re.match(r"^\s+type:\s*(\S+)", line):
                    kinds[current] = kind_of(re.match(r"^\s+type:\s*(\S+)", line).group(1))
        elif name == "Project.swift":
            for target, product in TUIST_TARGET.findall(read_text(path)):
                kinds[target] = kind_of(product)
    return {target: kind for target, kind in kinds.items() if kind}


def xcode_app_folders(files, swift_files):
    """{folder parts: kind} of an Xcode app project's own source folders: the folders beside a
    ``*.xcodeproj``, an XcodeGen ``project.yml`` or a Tuist ``Project.swift`` (found among the
    listed ``files``) that hold Swift files and are not a package or a test target. A folder named
    like one of the project's targets takes that target's kind (an app or extension is ``app``, a
    framework ``module``); any other is ``app``."""
    found = {}   # folder parts -> the project files and *.xcodeproj bundles it holds
    for path in files:
        parts = path.split("/")
        bundle = next((index for index, part in enumerate(parts[:-1]) if part.endswith((".xcodeproj", ".xcworkspace"))),
                      len(parts) - 1)
        named = parts[bundle].endswith(".xcodeproj") if bundle < len(parts) - 1 else parts[bundle] in XCODE_PROJECT_FILES
        if named and not any(part in HEAVY_DIRECTORIES for part in parts[:bundle]):
            found.setdefault(tuple(parts[:bundle]), set()).add(parts[bundle])
    projects = {folder: xcode_target_kinds("/".join(folder), names) for folder, names in found.items()}
    folders = {}
    for path in swift_files:
        parts = path.split("/")
        if "Sources" in parts:
            continue
        for project, kinds in projects.items():
            if tuple(parts[:len(project)]) != project or len(parts) < len(project) + 2:
                continue
            folder = list(project) + [parts[len(project)]]
            if folder[-1].endswith("Tests") or os.path.exists("/".join(folder + ["Package.swift"])):
                continue
            folders[tuple(folder)] = kinds.get(folder[-1], "app")
    return folders


def swift_default_kind(name, app_names):
    if name in app_names or name == "App" or name.endswith("App"):
        return "app"
    if name.endswith("Interface"):
        return "interface"
    if squashed(name) in SHARED_NAMES:
        return "shared"
    return "module"


def walk_swift(table, files=None):
    listing = listed(files)
    files = source_files(listing, (".swift",), lambda parts: False)
    project_folders = xcode_app_folders(listing, files)
    app_folders = [list(f) for f in sorted(project_folders, key=len, reverse=True)]
    app_names = {folder[-1] for folder, kind in project_folders.items() if kind == "app"}
    modules = {}
    targets = swift_source_targets(files)
    for path in files:
        found = swift_location(path.split("/"), app_folders, targets)
        if not found:
            continue
        name, root = found
        if name not in modules:
            project_kind = project_folders.get(tuple(root.split("/")))
            kind = declared_kind(table, name, root) or project_kind or swift_default_kind(name, app_names)
            modules[name] = Module(name, kind, root)
        modules[name].files.append(path)
    for name, module in modules.items():
        if name + "Interface" in modules and module.kind not in ("interface", "app"):
            module.interface = name + "Interface"
    return modules


# ---- Gradle

def gradle_location(parts):
    """(module path, root) of a Kotlin or Java file under ``<path>/src/main/``, or None."""
    if "src" not in parts or "build" in parts:
        return None
    src = parts.index("src")
    if src < 1 or src + 2 >= len(parts) or parts[src + 1] != "main":
        return None
    return "/".join(parts[:src]), "/".join(parts[:src])


def gradle_default_kind(path):
    segments = path.split("/")
    last = segments[-1]
    if last == "app":
        return "app"
    if last in GRADLE_INTERFACE_SEGMENTS:
        return "interface"
    if squashed(segments[0]) in SHARED_NAMES and last not in GRADLE_IMPLEMENTATION_SEGMENTS:
        return "shared"
    return "module"


def walk_gradle(table, files=None):
    files = source_files(listed(files), (".kt", ".java"), lambda parts: parts[-1] == "build")
    modules = {}
    for path in files:
        found = gradle_location(path.split("/"))
        if not found:
            continue
        name, root = found
        if name not in modules:
            modules[name] = Module(name, declared_kind(table, name, root) or gradle_default_kind(name), root)
        modules[name].files.append(path)
    for name, module in modules.items():
        group, _, last = name.rpartition("/")
        if last not in GRADLE_IMPLEMENTATION_SEGMENTS or module.kind == "app":
            continue
        module.interface = next((joined(group, s) for s in GRADLE_INTERFACE_SEGMENTS if joined(group, s) in modules), None)
    return modules


def gradle_index(modules, texts):
    """({(package, name): {module}}, {package: {module}}) — what a Kotlin or Java import resolves by."""
    by_name, by_package = {}, {}
    for module in modules.values():
        for path in module.files:
            package, _ = kotlin_read(texts[path])
            if not package:
                continue
            by_package.setdefault(package, set()).add(module.name)
            for declared in kotlin_declarations(texts[path]):
                by_name.setdefault((package, declared), set()).add(module.name)
    return by_name, by_package


def gradle_resolve(name, by_name, by_package):
    """The modules a Kotlin/Java import names: by package and type name, else by the longest
    declared package that is a prefix of it."""
    parts = name.split(".")
    for cut in range(len(parts) - 1, 0, -1):
        hit = by_name.get((".".join(parts[:cut]), parts[cut]))
        if hit:
            return hit
    for cut in range(len(parts), 0, -1):
        hit = by_package.get(".".join(parts[:cut]))
        if hit:
            return hit
    return set()


# ---- Node (web and React Native)

def package_roots(files=None):
    """{folder: package.json} of the root package and every workspace package (not in node_modules),
    down to four folders deep."""
    roots = {}
    for path in source_files(listed(files), ("package.json",), lambda parts: len(parts) > 4):
        folder, _, name = path.rpartition("/")
        if name != "package.json":
            continue
        try:
            with open(path, encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            data = {}
        roots[folder] = data if isinstance(data, dict) else {}
    return roots


def node_module_roots(table, packages, files):
    """Return each root's kind and the roots with a public boundary, before grouping loose files."""
    folders = set(p for p in packages if p)
    for path in files:
        parts = path.split("/")[:-1]
        folders.update("/".join(parts[:index]) for index in range(1, len(parts) + 1))
    roots = {}
    for kind in KINDS:
        for entry in table.get(kind, []):
            if is_pattern(entry):
                roots.update({folder: kind for folder in folders if folder_matches(folder, entry)})
    declared = set(roots)
    for folder in sorted(folders - declared):
        parts = folder.split("/")
        if len(parts) >= 2 and parts[-2] in NODE_MODULE_PARENTS:
            roots[folder] = "shared" if squashed(parts[-1]) in NODE_SHARED_NAMES else "module"
        elif len(parts) >= 2 and parts[-2] == "Modules":
            roots[folder] = "module"
    for folder, data in packages.items():
        if folder and folder not in declared and folder not in roots:
            name = (data.get("name") or folder).split("/")[-1]
            roots[folder] = "app" if folder.split("/")[0] == "apps" else (
                "shared" if squashed(name) in NODE_SHARED_NAMES else "module")
    # A shared module has both constraints. The convenience groups below have direction only.
    boundaries = {root for root, kind in roots.items() if kind != "app"}
    for base in {""} | {folder for folder, kind in roots.items() if kind == "app" and folder in packages}:
        for name in NODE_APP_FOLDERS:
            folder = joined(base, name)
            if folder in folders and folder not in declared:
                roots.setdefault(folder, "app")
        for name in NODE_SHARED_FOLDERS:
            for folder in (joined(base, name), joined(base, "src", name)):
                if folder in folders and folder not in declared:
                    roots.setdefault(folder, "shared")
    return roots, boundaries


def node_root_of(path, roots, packages):
    """The module root that holds a file (the longest), else ``.`` (the app) when the file sits
    in the repository's root or its ``src/`` root, the composition root; else None."""
    parts = path.split("/")
    for index in range(len(parts) - 1, 0, -1):
        folder = "/".join(parts[:index])
        if folder in roots:
            return folder
    return "." if "/".join(parts[:-1]) in ("", "src") else None


def probe(target, present):
    """The file an import of ``target`` (a path with or without its extension, or a folder) lands on."""
    target = target.replace("\\", "/")
    if target.startswith("./"):
        target = target[2:]
    if target in present:
        return target
    stem = target
    for extension in (".js", ".jsx", ".mjs", ".cjs"):
        if target.endswith(extension):   # TypeScript's ESM form names the .js of a .ts file
            stem = target[:-len(extension)]
    for extension in NODE_EXTENSIONS:
        if stem + extension in present:
            return stem + extension
    for extension in NODE_EXTENSIONS:
        if joined(target, "index" + extension) in present:
            return joined(target, "index" + extension)
    return None


def export_targets(exports):
    if isinstance(exports, str):
        yield exports
    elif isinstance(exports, dict):
        for value in exports.values():
            yield from export_targets(value)
    elif isinstance(exports, list):
        for value in exports:
            yield from export_targets(value)


def node_front_doors(root, data, present):
    """The files that are a module root's front door: its ``index``/``server`` entries (in the
    root or its ``src/``) and what its package.json ``main``/``module``/``types``/``exports`` name."""
    doors = set()
    for base in (root, joined(root, "src")):
        for stem in NODE_FRONT_DOOR_STEMS:
            for extension in NODE_EXTENSIONS:
                if joined(base, stem + extension) in present:
                    doors.add(joined(base, stem + extension))
    targets = [data.get(key) for key in NODE_ENTRY_FIELDS]
    for target in targets + list(export_targets(data.get("exports"))):
        if isinstance(target, str):
            found = probe(os.path.normpath(joined(root, target)), present)
            if found:
                doors.add(found)
    return doors


class TsConfigs:
    """The ``paths`` aliases of the nearest tsconfig.json (or jsconfig.json) to a file, with
    ``baseUrl`` and relative ``extends`` followed."""

    def __init__(self):
        self.cache = {}
        self.nearest = {}

    def aliases_for(self, path):
        folder = os.path.dirname(path)
        if folder not in self.nearest:
            found, probe_folder = [], folder
            while True:
                config = next((joined(probe_folder, n) for n in ("tsconfig.json", "jsconfig.json")
                               if os.path.isfile(joined(probe_folder, n))), None)
                if config:
                    found = self.load(config)
                    break
                if not probe_folder:
                    break
                probe_folder = os.path.dirname(probe_folder)
            self.nearest[folder] = found
        return self.nearest[folder]

    def load(self, config, depth=0):
        if config in self.cache:
            return self.cache[config]
        import jsonc  # beside this file
        self.cache[config] = []
        try:
            data = jsonc.load(config)
        except (OSError, ValueError):
            return []
        if not isinstance(data, dict):
            return []
        options = data.get("compilerOptions") or {}
        folder = os.path.dirname(config)
        inherited = []
        extends = data.get("extends")
        if isinstance(extends, str) and extends.startswith(".") and depth < 3:
            parent = os.path.normpath(joined(folder, extends if extends.endswith(".json") else extends + ".json"))
            inherited = self.load(parent, depth + 1)
        base = os.path.normpath(joined(folder, options["baseUrl"])) if options.get("baseUrl") else folder
        aliases = []
        for key, targets in (options.get("paths") or {}).items():
            if isinstance(targets, list):
                aliases.append((key, [os.path.normpath(joined(base, t)) for t in targets if isinstance(t, str)]))
        self.cache[config] = aliases or inherited
        return self.cache[config]


def workspace_names(packages):
    """Named local packages, indexed once per scan."""
    return {data["name"]: (folder, data) for folder, data in packages.items()
            if folder and isinstance(data.get("name"), str)}


def package_entry(folder, data, subpath, present):
    """Resolve the requested workspace entry without visiting unrelated exports."""
    exports = data.get("exports")
    if isinstance(exports, dict) and any(key.startswith(".") for key in exports):
        exports = exports.get("./" + subpath if subpath else ".")
    elif subpath:
        exports = None
    candidates = list(export_targets(exports))
    if not subpath:
        candidates.extend(data.get(key) for key in NODE_ENTRY_FIELDS)
    candidates.extend((subpath or "index", joined("src", subpath or "index")))
    for candidate in candidates:
        if isinstance(candidate, str):
            target = probe(os.path.normpath(joined(folder, candidate)), present)
            if target:
                return target
    return None


def node_resolve(specifier, path, present, tsconfigs, package_names):
    """Resolve a local import to its source file and optional workspace root."""
    if specifier.startswith("."):
        target = os.path.normpath(joined(os.path.dirname(path), specifier))
        return (None if target.startswith("..") else probe(target, present)), None
    aliases = tsconfigs.aliases_for(path)
    # TypeScript prefers an exact key, then the wildcard with the longest prefix.
    match = next(((key, targets) for key, targets in aliases if key == specifier), None)
    if match is None:
        match = max(((key, targets) for key, targets in aliases
                     if key.endswith("*") and specifier.startswith(key[:-1])),
                    key=lambda item: len(item[0]), default=None)
    if match:
        key, targets = match
        rest = specifier[len(key) - 1:] if key.endswith("*") else ""
        for target in targets:
            found = probe(os.path.normpath(target.replace("*", rest, 1)), present)
            if found:
                return found, None
    elif specifier.startswith("@/"):
        rest = specifier[2:]
        return probe(joined("src", rest), present) or probe(rest, present), None
    for name, (folder, data) in package_names.items():
        if specifier == name or specifier.startswith(name + "/"):
            return package_entry(folder, data, specifier[len(name) + 1:], present), folder
    return None, None


def walk_node(table, files=None):
    listing = listed(files)
    packages = package_roots(listing)
    files = [p for p in source_files(listing, NODE_EXTENSIONS, lambda parts: parts[-1] in NODE_TEST_DIRECTORIES
                                     or (len(parts) == 1 and parts[0] in ("dist", "build", "coverage", "out")))
             if not p.endswith(".d.ts") and not any(m in p.rsplit("/", 1)[-1] for m in (".test.", ".spec.", ".stories."))]
    roots, boundaries = node_module_roots(table, packages, files)
    modules = {}
    for path in files:
        root = node_root_of(path, roots, packages)
        if root is None:
            continue
        if root not in modules:
            modules[root] = Module(NODE_ROOT_NAME if root == "." else root, roots.get(root, "app"), root)
        modules[root].files.append(path)
    present = set(files)
    for root, module in modules.items():
        if root in boundaries:
            module.front_doors = node_front_doors(root, packages.get(root, {}), present)
    return modules, packages, present


def next_server_entries(packages, modules):
    """Only apply Next.js rules inside a package that declares Next.js itself."""
    fields = ("dependencies", "devDependencies", "peerDependencies")
    next_roots = {root for root, data in packages.items()
                  if any(isinstance(data.get(field), dict) and "next" in data[field] for field in fields)}
    entries = set()
    if next_roots:
        for module in modules.values():
            for path in module.front_doors or ():
                name, extension = os.path.splitext(os.path.basename(path))
                if name not in ("server", "index.server") or extension in (".cjs", ".cts"):
                    continue
                folder = os.path.dirname(path)
                while folder and folder not in packages:
                    folder = os.path.dirname(folder)
                if folder in next_roots:
                    entries.add(path)
    return entries


def has_feature_module(modules):
    """Whether the project has a feature module or interface that activates the check."""
    return any(m.kind in FRONT_DOOR_KINDS for m in modules.values())


def node_inventory():
    """Describe the same file ownership and public entries used for web and React Native imports."""
    modules, _, present = walk_node(read_kinds_file())
    entries = {}
    for root, module in modules.items():
        entries[root] = {
            "kind": module.kind,
            "files": sorted(module.files),
            "front_doors": sorted(module.front_doors) if module.front_doors is not None else None,
        }
        present.difference_update(module.files)
    return {"judged": has_feature_module(modules), "modules": entries, "unassigned": sorted(present)}


# ---- Python

def python_packages(files):
    """The project's packages as (name, path prefix parts): every listed `<dir>/__init__.py` under
    `src/` (the src layout), else at the repository root (the flat layout)."""
    found = []
    for base in (["src"], []):
        names = {path.split("/")[len(base)] for path in files
                 if path.split("/")[:len(base)] == base and path.count("/") == len(base) + 1 and path.endswith("/__init__.py")}
        found = [(name, base + [name]) for name in sorted(names - HEAVY_DIRECTORIES - PYTHON_TEST_DIRECTORIES)]
        if found:
            return found
    return found


def python_location(parts, packages):
    """(module, root parts) of a Python file, or None: under ONE project package its subpackage
    (a file at the package root is the app, named after the package); side by side, the package."""
    if any(p in PYTHON_TEST_DIRECTORIES for p in parts[:-1]):
        return None
    name = parts[-1]
    if name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py":
        return None
    for package, prefix in packages:
        if parts[:len(prefix)] != prefix or len(parts) <= len(prefix):
            continue
        rest = parts[len(prefix):]
        if len(rest) == 1 or len(packages) != 1:
            return package, prefix
        return rest[0], prefix + [rest[0]]
    return None


def walk_python(table, files=None):
    listing = listed(files)
    packages = python_packages(listing)
    project = packages[0][0] if len(packages) == 1 else None
    files = source_files(listing, (".py",), lambda parts: parts[-1].endswith(".egg-info") or (len(parts) == 1 and parts[0] in ("dist", "build")))
    modules = {}
    for path in files:
        found = python_location(path.split("/"), packages)
        if not found:
            continue
        name, root = found
        if name not in modules:
            default = "app" if name == project else ("shared" if squashed(name) in SHARED_NAMES else "module")
            modules[name] = Module(name, declared_kind(table, name, "/".join(root)) or default, "/".join(root))
        modules[name].files.append(path)
    return modules, packages, project


def python_target(parts, modules, project):
    """(module, the import's parts below that module) for one project import, else (None, None).
    The bare project package (``from shop import billing`` names ``shop`` too) is not the app;
    a file at its root (``shop.settings``) is."""
    if project is not None:
        if len(parts) > 1 and parts[1] in modules and parts[1] != project:
            return modules[parts[1]], parts[2:]
        app = modules.get(project)
        if app and len(parts) > 1 and os.path.isfile(f"{app.root}/{parts[1]}.py"):
            return app, parts[1:]
        return None, None
    if parts[0] in modules:
        return modules[parts[0]], parts[1:]
    return None, None


def python_inside(module, rests):
    """The first import that reaches inside a Python module (a submodule or an underscore name), or None."""
    for rest in rests:
        if not rest:
            continue
        base = f"{module.root}/{rest[0]}"
        if rest[0].startswith("_") or os.path.isfile(base + ".py") or os.path.isfile(base + "/__init__.py"):
            return f"{module.name}.{'.'.join(rest)}"
    return None


# ---------------------------------------------------------------- the judgments

def judge(importer, imported):
    """The rule an import from one module into another breaks, as (slug, words), or None."""
    if imported.kind == "app" and importer.kind != "app":
        return ("app-is-the-composition-root",
                f"{importer.name} imports {imported.name}, the app — nothing imports the app; it is where modules are connected")
    if importer.kind == "shared" and imported.kind != "shared":
        return ("shared-never-depends-on-features",
                f"{importer.name} (shared) imports {imported.name} — a shared module never depends on a feature module or the app")
    if imported.is_implementation and importer.kind != "app":
        return ("implementation-never-imports-implementation",
                f"{importer.name} imports {imported.name}, an implementation — depend on its interface, {imported.interface}; "
                "only the app wires implementations in")
    return None


def shortest_cycle(start, group, edges):
    """The shortest path from ``start`` back to itself inside one strongly connected group."""
    previous = {start: None}
    queue = collections.deque([start])
    while queue:
        node = queue.popleft()
        for other in sorted(edges.get(node, ())):
            if other == start:
                path = [node]
                while previous[path[-1]] is not None:
                    path.append(previous[path[-1]])
                return list(reversed(path)) + [start]
            if other in group and other not in previous:
                previous[other] = node
                queue.append(other)
    return [start, start]


def cycles(edges):
    """One dependency cycle per strongly connected group of modules, each as a list of names
    that starts and ends with the same one (Tarjan's algorithm, without recursion)."""
    index_of, low, on_stack, stack, groups = {}, {}, set(), [], []
    counter = 0
    for root in sorted(edges):
        if root in index_of:
            continue
        work = [(root, iter(sorted(edges.get(root, ()))))]
        index_of[root] = low[root] = counter
        counter += 1
        stack.append(root)
        on_stack.add(root)
        while work:
            node, children = work[-1]
            child = next(children, None)
            if child is not None:
                if child not in index_of:
                    index_of[child] = low[child] = counter
                    counter += 1
                    stack.append(child)
                    on_stack.add(child)
                    work.append((child, iter(sorted(edges.get(child, ())))))
                elif child in on_stack:
                    low[node] = min(low[node], index_of[child])
                continue
            work.pop()
            if work:
                low[work[-1][0]] = min(low[work[-1][0]], low[node])
            if low[node] == index_of[node]:
                group = set()
                while True:
                    top = stack.pop()
                    on_stack.discard(top)
                    group.add(top)
                    if top == node:
                        break
                if len(group) > 1:
                    groups.append(group)
    return sorted(shortest_cycle(min(group), group, edges) for group in groups)


def failures_for(platform, files=None):
    """The module failures for one platform, as (path, words) pairs, with the layout walked and
    whether any feature module was found — what main() prints and check_rules.py folds in.
    ``files`` is the scanner's listing of the project's files (``listed`` asks for it when None)."""
    layout = LAYOUT_OF_PLATFORM.get(platform)
    if layout is None:
        raise SystemExit(f"import_matrix: unknown platform '{platform}' "
                         f"(expected one of {', '.join(sorted(LAYOUT_OF_PLATFORM))})")
    table = read_kinds_file()
    files = listed(files)
    failures = []
    edges = {}
    first_edge = {}

    def note(importer, imported, path):
        if (importer.name, imported.name) not in first_edge:
            first_edge[(importer.name, imported.name)] = path
            edges.setdefault(importer.name, set()).add(imported.name)
        verdict = judge(importer, imported)
        if verdict:
            failures.append((path, f"{verdict[1]} [{verdict[0]}]"))

    if layout == "swift":
        modules = walk_swift(table, files)
        for module in sorted(modules.values(), key=lambda m: m.name):
            for path in sorted(module.files):
                for name in sorted(set(imports_in(read_text(path))) & set(modules) - {module.name}):
                    note(module, modules[name], path)
    elif layout == "gradle":
        modules = walk_gradle(table, files)
        texts = {path: read_text(path) for module in modules.values() for path in module.files}
        by_name, by_package = gradle_index(modules, texts)
        for module in sorted(modules.values(), key=lambda m: m.name):
            for path in sorted(module.files):
                reached = set()
                for name in kotlin_read(texts[path])[1]:
                    reached |= gradle_resolve(name, by_name, by_package)
                for name in sorted(reached - {module.name}):
                    note(module, modules[name], path)
    elif layout == "node":
        modules, packages, present = walk_node(table, files)
        tsconfigs = TsConfigs()
        package_names = workspace_names(packages)
        guarded = next_server_entries(packages, modules) if platform == "web" else set()
        owner = {path: module for module in modules.values() for path in module.files}
        for module in sorted(modules.values(), key=lambda m: m.name):
            for path in sorted(module.files):
                dependencies = list(typescript_dependencies(read_text(path)))
                if path in guarded and ("server-only", True) not in dependencies:
                    failures.append((path, 'add import "server-only" to this Next.js server entry so a client '
                                           'import fails the build [server-only]'))
                for specifier, _ in dependencies:
                    target, package_folder = node_resolve(specifier, path, present, tsconfigs, package_names)
                    imported = owner.get(target) if target else modules.get(package_folder)
                    if imported is None or imported is module:
                        continue
                    if target and imported.front_doors is not None and target not in imported.front_doors:
                        doors = ", ".join(sorted(imported.front_doors)) or f"an index file in {imported.root}"
                        failures.append((path, f"{module.name} imports {target} from inside {imported.name} — come in "
                                               f"through its front door ({doors}) [front-door]"))
                    note(module, imported, path)
    else:
        modules, packages, project = walk_python(table, files)
        names = {package for package, _ in packages}
        for module in sorted(modules.values(), key=lambda m: m.name):
            for path in sorted(module.files):
                parts = path.split("/")
                package = next(([p] + parts[len(prefix):-1] for p, prefix in packages if parts[:len(prefix)] == prefix), [])
                reached = {}
                for imported_parts in python_read(read_text(path), package, names)[1]:
                    target, rest = python_target(imported_parts, modules, project)
                    if target is not None and target is not module:
                        reached.setdefault(target.name, (target, []))[1].append(rest)
                for name in sorted(reached):
                    target, rests = reached[name]
                    inside = python_inside(target, rests) if target.kind in FRONT_DOOR_KINDS else None
                    if inside:
                        failures.append((path, f"{module.name} imports {inside} from inside {target.name} — come in "
                                               f"through its front door, the package {target.name} itself (its "
                                               "__init__ and __all__); a submodule or an _underscore name is internal [front-door]"))
                    note(module, target, path)
    if layout not in BUILD_REFUSES_CYCLES:
        for cycle in cycles(edges):
            failures.append((first_edge[(cycle[0], cycle[1])],
                             f"{' → '.join(cycle)} is a dependency cycle — break it with a lower shared module or an "
                             "interface the app wires in [no-cycles]"))
    judged = has_feature_module(modules)
    # A project not yet split into modules is advised, never refused (modules_advisory).
    return (failures if judged else []), layout, judged


def recognised(platform, files=None):
    """The modules this check recognises in the project as it is, as sorted (name, kind, root)
    rows: what an adoption preview shows. A reading, never a number a project has to reach."""
    walk = {"swift": walk_swift, "gradle": walk_gradle, "node": walk_node, "python": walk_python}[LAYOUT_OF_PLATFORM[platform]]
    walked = walk(read_kinds_file(), listed(files))
    modules = walked[0] if isinstance(walked, tuple) else walked
    return sorted((module.name, module.kind, module.root) for module in modules.values())


def modules_advisory(platform):
    """The no-modules advisory, as words, when the project holds no feature module; else None."""
    _failures, layout, judged = failures_for(platform)
    if judged:
        return None
    return (f"no modules found under the {layout} layout — every project is split into modules, each with a "
            f"designed public interface (MOD-1; the reasons are in {RESEARCH} in the standards). Advice, never a refusal.")


def main():
    parser = argparse.ArgumentParser(description="Check imports between modules.", allow_abbrev=False)
    parser.add_argument("--platform", choices=LAYOUT_OF_PLATFORM, default=os.environ.get("COAST_STANDARDS_PLATFORM"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--advisory", action="store_true", help="only report projects without feature modules")
    mode.add_argument("--inventory", action="store_true",
                      help="print web or React Native file ownership as JSON without checking imports")
    args = parser.parse_args()
    platform = args.platform
    if not platform:
        raise SystemExit("import_matrix.py: the project's platform is not known — set COAST_STANDARDS_PLATFORM "
                         "or pass --platform <name>; expected one of " + ", ".join(sorted(LAYOUT_OF_PLATFORM)))
    if args.inventory:
        if LAYOUT_OF_PLATFORM.get(platform) != "node":
            parser.error("--inventory requires --platform web or react-native")
        print(json.dumps(node_inventory(), indent=2, sort_keys=True))
        return 0
    if args.advisory:
        words = modules_advisory(platform)
        if words:
            print(f"ADVISORY no-modules: {words}")
        return 0
    failures, layout, judged = failures_for(platform)
    for path, words in failures:
        print(f"FAIL import-matrix {path}: {words}")
    if failures:
        return 1
    print("PASS import-matrix" + ("" if judged else f" — no modules found under the {layout} layout"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
