"""Run the local reference generator against actual project layouts."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "project_docs.py"


class ReferenceTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=self.root, check=True)

    def write(self, path, text):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")

    def run_docs(self, platform, *args, expected=0):
        result = subprocess.run([sys.executable, SCRIPT, "--platform", platform, *args], cwd=self.root,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, expected, result.stderr + result.stdout[:500])
        return result.stdout

    def test_web_reference_reflects_real_comments_internal_functions_and_missing_coverage(self):
        folder = "src/modules/orders"
        self.write(folder + "/MODULE.md", "# Orders\n\nReserve stock for a customer.\n")
        self.write(folder + "/index.ts", "/** Place an order. */\nexport function place() { return reserve(); }\n"
                   "const reserve = () => 1;\nclass Ledger {\n/** Read <private> state. */\nprivate read() {}\n}\n")
        self.write("tests/ignored.test.ts", "function ignoreMe() {}")
        self.write("eslint.config.mjs", "export default [];")
        self.write(".next/server/app/page.js", "function bundled() {}")
        self.write("coverage/highlight.js", "function highlight() {}")
        self.write(".coast-eng-standards/checks/sample.ts", "function tool() {}")
        report = json.loads(self.run_docs("web", "--json", "--check", expected=1))
        self.assertEqual(list(report["modules"]), [folder])
        module = report["modules"][folder]
        self.assertEqual(module["entries"], [folder + "/index.ts"])
        self.assertEqual(module["guide"]["summary"], "Reserve stock for a customer.")
        symbols = {item["name"]: item["doc"] for item in module["files"][folder + "/index.ts"]}
        self.assertEqual(symbols["place"], "Place an order.")
        self.assertEqual(symbols["Ledger.read"], "Read <private> state.")
        self.assertEqual(report["missing"], [folder + "/index.ts:3: reserve needs a description"])
        self.assertEqual(report["problems"], [])
        text = self.run_docs("web")
        self.assertIn("&lt;private&gt;", text)
        self.assertNotIn("ignoreMe", text)
        self.assertNotIn("tool()", text)
        self.write(folder + "/index.ts", "/** Replaces a reservation. */ export function replace() {}\n")
        self.run_docs("web", "--write", "--check")
        output = self.root / ".git/coast-eng-standards-gate"
        self.assertIn("Replaces a reservation.", (output / "reference.md").read_text())
        self.assertNotIn("Ledger", (output / "reference.json").read_text())

    def test_python_docstrings_nested_helpers_unparseable_files_and_links(self):
        self.write("src/store/__init__.py", "")
        self.write("src/store/orders/__init__.py", "class Cart:\n    def save(self):\n        \"\"\"Persist the draft.\"\"\"\n"
                   "        def _nested():\n            return 1\n        return _nested()\n")
        self.write("src/store/bad.py", "def broken(:")
        (self.root / "src/store/link.py").symlink_to("orders/__init__.py")
        text = self.run_docs("python", "--check", expected=1)
        self.assertIn("Cart.save._nested", text)
        self.assertIn("bad.py", text)
        self.assertIn("link.py", text)
        self.assertIn("Persist the draft.", self.run_docs("python"))

    def test_native_modules_include_private_methods_and_real_documentation(self):
        for platform, path, src in [
            ("ios", "Sources/Orders/Stock.swift", "struct Stock {\n/// Reserve stock.\nprivate func reserve() {}\n}"),
            ("macos", "Sources/Orders/Stock.swift", "struct Stock {\n/// Reserve stock.\nprivate func reserve() {}\n}"),
            ("android", "orders/src/main/kotlin/Stock.kt", "class Stock {\n/** Reserve stock. */\nprivate fun reserve() {}\n}"),
            ("android", "orders/src/main/java/Stock.java", "class Stock {\n/** Reserve stock. */\nprivate void reserve() {}\n}"),
            ("react-native", "src/modules/orders/index.ts", "class Stock {\n/** Reserve stock. */\nprivate reserve() {}\n}"),
        ]:
            with self.subTest(platform=platform, path=path):
                self.write(path, src)
                report = json.loads(self.run_docs(platform, "--json"))
                rows = next(m["files"][path] for m in report["modules"].values() if path in m["files"])
                self.assertIn(("Stock.reserve", "Reserve stock."), [(row["name"], row["doc"]) for row in rows])

    def test_deferred_work_is_rebuilt_and_the_stale_marker_fails(self):
        path = "src/modules/audio/index.ts"
        self.write("src/modules/audio/MODULE.md", "# Audio\n\nStore audio.\n")
        tag = "/** @deferred Audio storage <pending> | Keep the script */\n"
        source = "export function saveBlocks() { return SaveResult.NotImplementedYet; }"
        self.write(path, tag + source)
        report = json.loads(self.run_docs("web", "--json", "--deferred", "--check"))
        self.assertEqual(report["deferred"][0]["name"], "saveBlocks")
        self.assertEqual(report["deferred"][0]["path"], path)
        self.assertIn("Keep the script", self.run_docs("web", "--deferred"))
        self.assertIn("&lt;pending&gt;", self.run_docs("web"))
        self.write(path, tag + source.replace("SaveResult.NotImplementedYet", "writeBlocks()"))
        self.assertIn("saveBlocks", self.run_docs("web", "--deferred", "--check", expected=1))
        self.write(path, "export function saveBlocks() {}")
        self.assertIn("saveBlocks", self.run_docs("web", "--deferred", "--check", expected=1))
        self.write(path, "/** Save audio. */\nexport function saveBlocks() { return writeBlocks(); }")
        self.assertEqual(json.loads(self.run_docs("web", "--deferred", "--json", "--check"))["deferred"], [])

    def test_standalone_gap_check_is_independent_of_module_adoption(self):
        self.write("src/legacy.ts", "function save() { persist(); }\n")
        self.assertEqual(json.loads(self.run_docs("web", "--deferred", "--json", "--check"))["problems"], [])
        self.write("src/legacy.ts", "function save() { // TODO\n}\n")
        self.assertIn("save", self.run_docs("web", "--deferred", "--check", expected=1))
