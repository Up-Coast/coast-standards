"""Check Swift database ownership at the module boundary. No Swift code is executed."""

from __future__ import annotations

import re
import subprocess

import import_matrix
import literals


# A type's conformance is evidence of UI. An extension of a record named Row is not.
SCREEN = re.compile(
    r"\b(?:struct|extension|class|enum)\s+(?P<name>\w+)(?:\s*<[^{};]*>)?\s*:[^{};]*"
    r"\b(?:View|ViewModifier|UIViewRepresentable|NSViewRepresentable|UIViewControllerRepresentable|"
    r"NSViewControllerRepresentable|UIViewController|NSViewController|UIView|NSView)\b"
    r"|\b(?:some|any)\s+(?:SwiftUI\s*\.\s*)?View\b|@ViewBuilder\b")
DECLARATION = re.compile(r"\b(?:struct|class|enum|actor|protocol)\s+(\w+)")
EXTENSION = re.compile(r"\bextension\s+(?:(\w+)\s*\.\s*)?(\w*(?:View|Screen|Sheet|Panel|Card))\b")
SWIFT_STORE = re.compile(
    r"@(?:(?:SwiftData|CoreData)\s*\.\s*)?(?:Query|FetchRequest|SectionedFetchRequest)\b"
    r"|@Environment\s*\(\s*\\\s*\.\s*(?:managedObjectContext|modelContext|dataContext)\b"
    r"|\b(?:NSManagedObjectContext|ModelContext|NSFetchRequest|FetchDescriptor)\b"
    r"|\b(?:context|modelContext|dataContext|managedObjectContext|viewContext|dbContext)\s*[?!]?\s*\.\s*"
    r"(?:fetch|fetchCount|insert|delete|save|rollback|execute|registeredModel|model)\s*\(")


# Crossing the Swift package boundary with a raw handle would defeat access control.
RAW_HANDLE = (r"\b(?:ModelContext|ModelContainer|NSManagedObjectContext|NSPersistentContainer|"
              r"DatabaseQueue|DatabasePool|DatabaseReader|DatabaseWriter|(?:GRDB\s*\.\s*)?Database)\b")
EXPOSED = re.compile(
    r"\b(?:public|open|package)\s+(?:(?:static|final|class|nonisolated|mutating|lazy)\s+)*"
    r"(?:(?:let|var|typealias)\s+\w+\s*[:=]\s*|(?:func\s+\w+|init)\s*[^{};]*?)"
    + RAW_HANDLE)
EXPORT = re.compile(r"(?:@_exported|\bpublic|\bpackage)\s+$")
ALIAS = re.compile(r"\b(?:public|package)\s+typealias\s+\w+\s*=\s*(?:SwiftData\s*\.\s*)?PersistentIdentifier\b")


def snapshot_texts(paths, ref):
    """Read the same index or commit as the diff, including unchanged sibling files."""
    if ref is None:
        for path in paths:
            yield path, import_matrix.read_text(path)
        return
    # Batch reads avoid starting a separate Git process per source file.
    for start in range(0, len(paths), 128):
        chunk = paths[start:start + 128]
        request = "".join(f"{ref}:{path}\n" for path in chunk)
        data = subprocess.run(["git", "cat-file", "--batch"], input=request.encode(),
                              stdout=subprocess.PIPE, check=True).stdout
        offset = 0
        for path in chunk:
            header = data.index(b"\n", offset)
            parts = data[offset:header].split()
            if len(parts) != 3 or parts[1] != b"blob":
                raise ValueError(f"Cannot read Swift source for the module check: {path}")
            size = int(parts[2])
            offset = header + 1
            yield path, data[offset:offset + size].decode("utf-8", errors="replace")
            offset += size + 1


class SwiftTypes:
    """Resolve extension names using declarations from the same source snapshot."""

    def __init__(self):
        self.declared = {}
        self.views = {}

    def index(self, owner, code):
        """Record named types and UI conformances. Return whether this file contains UI."""
        for name in DECLARATION.findall(code):
            self.declared.setdefault(name, set()).add(owner)
        screen = False
        for match in SCREEN.finditer(code):
            screen = True
            if match["name"]:
                self.views.setdefault(match["name"], set()).add(owner)
        return screen

    def is_ui(self, owner, qualifier, name, imported):
        """Prefer a qualified, local or imported declaration over an unrelated namesake."""
        targets = self.declared.get(name, set())
        if qualifier:
            targets = targets.intersection({qualifier})
        elif owner in targets:
            targets = {owner}
        else:
            targets = targets.intersection(imported) or targets
        # Only an unresolved extension still needs the conservative suffix fallback.
        return not targets or bool(targets.intersection(self.views.get(name, ())))


def findings(signature, files, classes, snapshots, head):
    """Evaluate every relevant member in a changed target, even on a one-file commit."""
    import check_rules as rules

    def eligible(path):
        return (rules.files_match(signature, path, classes.extensions)
                and rules.class_applies(signature, classes.classify(path)))

    requested = {path for path in files if eligible(path)}
    if not requested:
        return []
    ref = None
    listing = files
    if snapshots is not None:
        if any(c.blob is not None for c in snapshots.values()):
            ref = head or ""
            listing = (rules.git("ls-tree", "-r", "--name-only", "-z", ref)
                       if ref else rules.git("ls-files", "-z")).split("\0")
        else:
            listing = rules.project_files()
    listing = sorted(set(listing).union(requested) - {""})
    kinds = import_matrix.read_kinds_file()
    storage = kinds.get("storage")
    modules = import_matrix.walk_swift(kinds, listing)
    groups, other_targets = [], []
    loose = requested.copy()
    for module in modules.values():
        if not requested.intersection(module.files):
            other_targets.append(module)
            continue
        loose.difference_update(module.files)
        groups.append((module.name, [p for p in module.files if eligible(p)]))
    groups.extend((None, [path]) for path in sorted(loose))

    imports = re.compile(signature["pattern"], re.MULTILINE)
    types = SwiftTypes()
    pending = []
    unresolved = set()
    for owner, members in groups:
        screen = None
        accesses, leaks, network = set(), set(), set()
        extensions = []
        for path, src in snapshot_texts(members, ref):
            code = literals.swift_code(src)
            if types.index(owner, code) or (owner is None and classes.classify(path) in ("ui", "ui_lib")):
                screen = screen or path
            candidates = EXTENSION.findall(code)
            if candidates:
                imported = set(import_matrix.imports_in(code))
                extensions.extend((path, qualifier, name, imported) for qualifier, name in candidates)
            for match in imports.finditer(code):
                line = code.count("\n", 0, match.start()) + 1
                if match.group(1) == "Alamofire":
                    network.add((path, line))
                    continue
                accesses.add((path, line))
                if EXPORT.search(code[:match.start()]):
                    leaks.add((path, line))
            for match in SWIFT_STORE.finditer(code):
                accesses.add((path, code.count("\n", 0, match.start()) + 1))
            for pattern in (EXPOSED, ALIAS):
                for match in pattern.finditer(code):
                    leaks.add((path, code.count("\n", 0, match.start()) + 1))
        if not (accesses or network or leaks):
            continue
        if not screen:
            unresolved.update(name for _, qualifier, name, _ in extensions
                              if qualifier or owner not in types.declared.get(name, ()))
        pending.append((owner, screen, extensions, accesses, network, leaks))

    # A diff can change only the conformance. Resolve names across unchanged targets
    # without judging those targets or reading the entire project on ordinary edits.
    if unresolved and other_targets:
        owners = {p: module.name for module in other_targets for p in module.files if eligible(p)}
        for path, src in snapshot_texts(sorted(owners), ref):
            if any(name in src for name in unresolved):
                types.index(owners[path], literals.swift_code(src))

    failures = []
    for owner, screen, extensions, accesses, network, leaks in pending:
        screen = screen or next((path for path, qualifier, name, imported in extensions
                                 if types.is_ui(owner, qualifier, name, imported)), None)
        if screen:
            message = (f"{owner} contains UI in {screen}. " if owner else "") + signature["words"]
            failures.extend((path, line, message) for path, line in sorted(accesses | network))
        elif storage is not None and owner not in storage:
            failures.extend((path, line, f"{owner or path} is outside the declared storage targets. "
                             "Use their public API") for path, line in sorted(accesses))
        failures.extend((path, line, "keep raw database handles and storage framework exports internal "
                         "to the storage target. Expose domain operations and values instead")
                        for path, line in sorted(leaks) if not screen or (path, line) not in accesses)
    return failures
