"""Tests for the TypeScript and Python sides of check_doc_comments.py (enforcement task E2.9).

The fail plants hold one undocumented declaration per shape the scanners once missed;
the pass plants hold the same shapes documented. Each test names the exact lines.

Run from the repo root:  python3 -m unittest -q enforcement.checks.tests.test_doc_comments
"""

import os
import subprocess
import sys
import tempfile
import unittest

CHECKS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLANTS = os.path.join(CHECKS_DIR, "tests", "plants")
sys.path.insert(0, CHECKS_DIR)

import check_doc_comments as dc  # noqa: E402


def reported(platform, name):
    path = os.path.join(PLANTS, platform, name)
    return [(line, entry) for _, line, entry in dc.undocumented([path], platform)]


class TypeScriptTests(unittest.TestCase):
    def test_the_fail_plant_reports_every_shape_once(self):
        self.assertEqual(reported("web", "doc-comments.fail.tsx"), [
            (9, "StatusPanel.title (var)"),      # after a multi-line @Component({ … }) decorator
            (10, "StatusPanel.save (func)"),
            (13, "greet (function)"),            # after the decorated class: the file is not silenced
            (19, "orphaned (function)"),         # a blank line between the /** */ and the declaration
            (21, "quote (const)"),               # a " inside a single-quoted string
            (23, "banner (const)"),              # a " and a ${ } inside a template string
            (25, "Note (function)"),             # an apostrophe in JSX text
            (29, "afterStrings (function)"),     # still seen after every string above
        ])

    def test_the_pass_plant_reports_nothing(self):
        self.assertEqual(reported("web", "doc-comments.pass.tsx"), [])

    def test_a_decorator_counts_its_braces(self):
        source = "@Component({\n  selector: 'x',\n})\nexport class A {\n  run() {}\n}\nexport function later() {}\n"
        names = [(d.name, [m.name for m in d.members]) for d in dc.ts_declarations(source)]
        self.assertEqual(names, [("A", ["run"]), ("later", [])])

    def test_the_js_sanitizer_empties_strings_and_reads_interpolations(self):
        self.assertEqual(dc.sanitize_js("const a = 'it\"s';"), "const a = '';")
        self.assertEqual(dc.sanitize_js("const t = `x ${ f({a: `y`}) } {`;"), "const t = `${ f({a: ``}) }`;")
        self.assertEqual(dc.sanitize_js("<p>Don't {x}</p>"), "<p>Don't {x}</p>")
        self.assertEqual(dc.sanitize_js("a; // note\n/* gone\n*/ b"), "a; //\n \n b")
        self.assertEqual(dc.sanitize_js("/** kept */ c"), "/** kept */ c")

    def test_a_blank_line_breaks_the_doc_and_a_comment_line_does_not(self):
        broken = dc.ts_declarations("/** doc */\n\nexport function a() {}\n")
        kept = dc.ts_declarations("/** doc */\n// eslint-disable-next-line\nexport function a() {}\n")
        self.assertEqual([d.doc for d in broken], [""])
        self.assertEqual([d.doc for d in kept], ["doc"])


class PythonTests(unittest.TestCase):
    def test_the_fail_plant_reports_every_shape_once(self):
        self.assertEqual(reported("python", "doc-comments.fail.py"), [
            (4, "Draft (class)"),         # a trailing comment on the class line
            (5, "Draft.save (func)"),     # a trailing comment on the def line
            (8, "Draft.render (func)"),   # the def whose body holds a nested function; the nested one is not listed
            (14, "Draft.title (func)"),   # a decorated method
            (21, "publish (func)"),       # a trailing comment on a module-level def
            (29, "parse (func)"),         # the @overload implementation; the signatures are not listed
        ])

    def test_the_pass_plant_reports_nothing(self):
        self.assertEqual(reported("python", "doc-comments.pass.py"), [])

    def test_nesting_is_exact(self):
        source = "class A:\n    '''d'''\n    def m(self):\n        def inner():\n            pass\n    class B:\n        def k(self):\n            pass\n    class _C:\n        def k(self):\n            pass\n"
        found = []
        for declaration in dc.python_declarations(source):
            dc.collect_undocumented(declaration, "", found, "python")
        self.assertEqual([entry for _, _, entry in found], ["A.m (func)", "A.B (class)", "A.B.k (func)"])

    def test_overloads_setters_and_empty_docstrings(self):
        source = ("from typing import overload\n@overload\ndef f(x: int): ...\n@overload\ndef f(x: str): ...\n"
                  "def f(x):\n    ''\n    return x\nclass P:\n    '''d'''\n    @property\n    def v(self):\n        '''d'''\n"
                  "    @v.setter\n    def v(self, x):\n        pass\n")
        found = []
        for declaration in dc.python_declarations(source):
            dc.collect_undocumented(declaration, "", found, "python")
        self.assertEqual([(line, entry) for line, _, entry in found], [(6, "f (func)")])

    def test_a_file_that_does_not_parse_reports_nothing(self):
        self.assertEqual(dc.python_declarations("def broken(:\n    pass\n"), [])



def swift_entries(source):
    """(entry, is_public, has_doc) for every Swift declaration, members as ``Type.member``."""
    found = []

    def walk(declaration, path):
        here = f"{path}.{declaration.name}" if path else declaration.name
        found.append((here, declaration.kind, declaration.is_public, bool(declaration.doc)))
        for member in declaration.members:
            walk(member, here)

    for declaration in dc.swift_declarations(source):
        walk(declaration, "")
    return found


class SwiftShapeTests(unittest.TestCase):
    """One fixture per declaration shape the check once missed (the compiler's parser reads all four)."""

    def test_swift_multiline_escapes_preserve_the_next_declaration_line(self):
        for pounds in ("", "#"):
            with self.subTest(pounds=pounds):
                escape = "\\" + pounds
                source = (
                    'func first() {\n'
                    f'    let text = {pounds}"""\n'
                    f'    continued {escape}\n'
                    f'    text {escape}(max(\n'
                    '        1, 2))\n'
                    f'    """{pounds}\n'
                    '}\n'
                    'public func after() {}\n'
                )
                self.assertEqual([(item.name, item.line) for item in dc.swift_declarations(source)],
                                 [("first", 1), ("after", 8)])

    def test_a_multi_name_binding_is_one_declaration_per_name(self):
        found = swift_entries("public struct S {\n    public var x, y: Int\n}\n")
        self.assertEqual([e[0] for e in found], ["S", "S.x", "S.y"])
        self.assertTrue(all(e[2] for e in found))

    def test_a_backticked_name_is_read_without_its_backticks(self):
        found = swift_entries("public struct S {\n    public var `default`: Int\n    public func `repeat`() {}\n}\n")
        self.assertEqual([e[0] for e in found], ["S", "S.default", "S.repeat"])

    def test_a_type_header_wrapped_onto_a_second_line_still_opens_its_body(self):
        source = "public struct Wide\n    : Equatable,\n      Hashable\n{\n    public var inside: Int\n}\npublic func after() {}\n"
        found = swift_entries(source)
        self.assertEqual([e[0] for e in found], ["Wide", "Wide.inside", "after"])

    def test_an_extension_keeps_its_whole_dotted_name(self):
        found = swift_entries("public extension Outer.Inner {\n    func added() {}\n}\n")
        self.assertEqual([e[0] for e in found], ["Outer.Inner", "Outer.Inner.added"])
        self.assertTrue(found[1][2])

    def test_an_extension_on_a_generic_or_wrapped_name(self):
        found = swift_entries("extension Outer.Inner<Int>\n    where Element: Equatable\n{\n    public func added() {}\n}\n")
        self.assertEqual([e[0] for e in found], ["Outer.Inner<Int>", "Outer.Inner<Int>.added"])

    def test_the_four_shapes_are_reported_when_undocumented(self):
        source = ("public struct S {\n    public var x, y: Int\n    public var `default`: Int\n}\n"
                  "public struct Wide\n    : Equatable\n{\n    public var inside: Int\n}\n"
                  "public extension Outer.Inner {\n    func added() {}\n}\n")
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "Sources", "M", "A.swift")
            os.makedirs(os.path.dirname(path))
            with open(path, "w") as handle:
                handle.write(source)
            entries = [entry for _, _, entry in dc.undocumented([path], "macos")]
        self.assertEqual(entries, ["S (struct)", "S.x (var)", "S.y (var)", "S.default (var)", "Wide (struct)",
                                   "Wide.inside (var)", "Outer.Inner.added (func)"])



class WholeTreeTests(unittest.TestCase):
    """``--all`` counts the project's own files: the ones git lists."""

    def test_a_git_ignored_folder_is_not_counted(self):
        with tempfile.TemporaryDirectory() as folder:
            for relative, text in ((".gitignore", "BuildOutput/\n"),
                                   ("Sources/Home/Home.swift", "public struct Home {}\n"),
                                   ("BuildOutput/checkouts/fetcher/Sources/Fetcher/Fetcher.swift", "public struct Fetcher {}\n")):
                os.makedirs(os.path.dirname(os.path.join(folder, relative)), exist_ok=True)
                with open(os.path.join(folder, relative), "w", encoding="utf-8") as handle:
                    handle.write(text)
            self.addCleanup(os.chdir, os.getcwd())
            os.chdir(folder)
            self.assertEqual(sorted(dc.tree_files()),   # no repository: nothing says what is ignored
                             ["BuildOutput/checkouts/fetcher/Sources/Fetcher/Fetcher.swift", "Sources/Home/Home.swift"])
            subprocess.run(["git", "init", "-q"], check=True)
            self.assertEqual(dc.tree_files(), ["Sources/Home/Home.swift"])


if __name__ == "__main__":
    unittest.main()
