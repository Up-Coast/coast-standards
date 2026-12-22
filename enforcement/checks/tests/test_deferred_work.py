"""Run the real change checker against complete, absent and deliberately deferred effects."""
import unittest

from test_check_rules import Repo, sh


class DeferredWorkTests(unittest.TestCase):
    def setUp(self):
        self.repo = Repo()
        self.addCleanup(self.repo.cleanup)

    def check(self, path, source, platform="web", expected=1):
        self.repo.write(path, source)
        code, output = self.repo.run("--platform", platform, "--only", "unfinished-function", "--files", path)
        self.assertEqual(code, expected, output)
        if expected:
            self.assertIn(":unfinished-function:", output)

    def test_deleting_only_the_implementation_checks_the_index_over_the_working_file(self):
        path = "Sources/App/Audio.swift"
        before = "func saveAudioBlocks() {\n    persist()\n}\nfunc oldGap() {}\n"
        self.repo.write(path, before)
        base = self.repo.commit("start")
        self.repo.write(path, before.replace("    persist()\n", ""))
        sh(self.repo.path, "git", "add", path)
        self.repo.write(path, before)
        flags = ["--platform", "ios", "--only", "unfinished-function"]
        code, output = self.repo.run("--staged", *flags)
        self.assertEqual(code, 1, output)
        self.assertIn("Audio.swift:1:unfinished-function", output)
        self.assertNotIn("Audio.swift:3:unfinished-function", output)
        sh(self.repo.path, "git", "commit", "-qm", "remove body")
        self.assertEqual(self.repo.run(base, "HEAD", *flags)[0], 1)
        self.assertEqual(self.repo.run(base, "WORKTREE", *flags)[0], 0)

    def test_only_a_documented_explicit_deferral_is_callable(self):
        doc = "/// @deferred Audio blocks are not stored | Save the script only\n"
        signature = "func saveAudioBlocks(_ blocks: [Block]) async throws -> SaveResult "
        body = "{ return .notImplementedYet }"
        self.check("Audio.swift", doc + signature + body, "ios", 0)
        for declaration in [signature + body, doc + signature + "{}", doc + signature + "{ return .saved }",
                            doc + signature + "{ persist(); return .notImplementedYet }",
                            "/// @deferred later\n" + signature + body, doc + "struct Unrelated {}"]:
            with self.subTest(declaration=declaration):
                self.check("Audio.swift", declaration, "ios")

    def test_real_placeholders_and_non_implementations(self):
        for platform, path, bad, good in [
            ("python", "src/audio.py", "async def save():\n    raise NotImplementedError()",
             "class A(Protocol):\n    def save(self): ...\n@abstractmethod\ndef load(): pass"),
            ("android", "Audio.kt", 'fun save() = TODO("later")', 'interface Audio { fun save() }'),
            ("android", "Audio.java", 'class Store { public void save() {} }', 'interface Store { void save(); }'),
            ("web", "src/audio.ts", 'export const save = async () => { /* pending */ }',
             'const sample = "function save() {}";\nregister(() => {});'),
            ("web", "src/audio.js", 'class Store { async save() {} }', 'class Store { constructor() {} }'),
            ("web", "src/audio.tsx", 'export function save() { throw new Error("Not implemented"); }',
             'function save() { throw new Error("Access denied"); }'),
            ("ios", "Audio.swift", 'func save() { /* later */ }',
             'protocol Audio { func save() }\nlet sample = "func fake() {}"'),
            ("macos", "Audio.swift", 'func save() { return }',
             '/// @no-op This callback intentionally discards progress\nfunc onProgress() {}'),
        ]:
            with self.subTest(path=path):
                self.check(path, bad, platform)
                self.check(path, good, platform, 0)

    def test_docs_strings_and_test_doubles_are_not_production_bodies(self):
        self.check("src/index.ts", "/** Example function f() {} */\nexport function good() {return 1;}", expected=0)
        self.check("src/index.ts", "const ref = `/** @deferred testing | example */ function fake() {}`;", expected=0)
        self.check("tests/fixture.ts", "export function fake() {}", expected=0)
        self.check("src/index.ts", "/** @no-op unused */\nexport function save() { saveData(); }")

    def test_removing_only_a_marker_cannot_hide_a_reserved_result(self):
        path = "Sources/App/Audio.swift"
        body = "func save() -> Result { return .notImplementedYet }\n"
        self.repo.write(path, "/// @deferred Audio storage | Retain script\n" + body)
        self.repo.commit("defer")
        self.repo.write(path, body)
        code, output = self.repo.run("HEAD", "WORKTREE", "--platform", "ios", "--only", "unfinished-function")
        self.assertEqual(code, 1, output)

    def test_comments_and_annotations_cannot_hide_an_empty_method(self):
        self.check("src/app.ts", "function save() {\n // TODO save audio\n}")
        self.check("Audio.swift", "@MainActor public func save() {}", "macos")
        self.check("Audio.kt", 'fun save() { throw NotImplementedError("later") }', "android")
        self.check("Audio.swift", "/// @deferred Storage absent | Keep script\n@MainActor\n"
                   "func save() -> SaveResult { return .notImplementedYet }", "ios", 0)
