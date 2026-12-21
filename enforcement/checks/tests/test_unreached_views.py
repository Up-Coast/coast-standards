"""Tests for the ``unreached-view`` built-in (rule 08, task E4.5).

Plants in throwaway git repositories, one per platform family: a public view
constructed only by a gallery, a preview or a test FAILS; the same view
constructed on a route PASSES; a view behind a feature flag passes (a
construction inside ``if flag`` is a construction); a ``not-mounted-yet:`` tag
above the declaration passes and names its task; a non-public view is never
judged. Run from the repo root:
python3 -m unittest discover -s enforcement/checks/tests
"""

import os
import sys
import unittest

CHECKS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, CHECKS_DIR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import check_rules as cr  # noqa: E402
import unreached_views as uv  # noqa: E402
from test_check_rules import Repo  # noqa: E402

SWIFT_VIEW = "import SwiftUI\n/// The map.\npublic struct StrategyMapView: View { public var body: some View { Text(\"m\") } }\n"
SWIFT_TAGGED = ("import SwiftUI\n/// The map.\n/// not-mounted-yet: S12 — the empty-map home\n"
                "public struct StrategyMapView: View { public var body: some View { Text(\"m\") } }\n")
SWIFT_PREVIEW_ONLY = SWIFT_VIEW + "#Preview {\n    StrategyMapView()\n}\n"


def failures(repo, platform):
    code, out = repo.run("--tree", "--platform", platform)
    lines = [line for line in out.splitlines() if "unreached-view" in line and line.startswith("FAIL")]
    return code, lines


class SwiftUnreachedViewTests(unittest.TestCase):
    def setUp(self):
        self.repo = Repo()

    def tearDown(self):
        self.repo.cleanup()

    def test_criterion_gallery_only_fails(self):
        self.repo.write("Sources/StrategyUI/StrategyMapView.swift", SWIFT_VIEW)
        self.repo.write("Sources/StrategyUI/MapEntries.swift", "let entry = StrategyMapView()\n")
        self.repo.write("Tests/StrategyUITests/MapTests.swift", "let v = StrategyMapView()\n")
        self.repo.commit("gallery only")
        code, lines = failures(self.repo, "ios")
        self.assertEqual(code, 1)
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("StrategyMapView.swift:3", lines[0])
        self.assertIn("not-mounted-yet", lines[0])

    def test_criterion_preview_only_fails(self):
        self.repo.write("Sources/StrategyUI/StrategyMapView.swift", SWIFT_PREVIEW_ONLY)
        self.repo.commit("preview only")
        code, lines = failures(self.repo, "ios")
        self.assertEqual(len(lines), 1, lines)

    def test_criterion_a_route_passes(self):
        self.repo.write("Sources/StrategyUI/StrategyMapView.swift", SWIFT_VIEW)
        self.repo.write("Sources/StrategyUI/MapEntries.swift", "let entry = StrategyMapView()\n")
        self.repo.write("Sources/App/Views/StrategyMapPane.swift", "struct Pane: View { var body: some View { StrategyMapView() } }\n")
        self.repo.commit("mounted")
        code, lines = failures(self.repo, "ios")
        self.assertEqual(lines, [])

    def test_criterion_a_feature_flag_is_a_route(self):
        self.repo.write("Sources/StrategyUI/StrategyMapView.swift", SWIFT_VIEW)
        self.repo.write("Sources/App/Views/Shell.swift",
                        "struct Shell: View { var body: some View { if Flags.map { StrategyMapView() } else { Text(\"\") } } }\n")
        self.repo.commit("flagged")
        code, lines = failures(self.repo, "ios")
        self.assertEqual(lines, [])

    def test_criterion_a_named_deferral_passes(self):
        self.repo.write("Sources/StrategyUI/StrategyMapView.swift", SWIFT_TAGGED)
        self.repo.write("Sources/StrategyUI/MapEntries.swift", "let entry = StrategyMapView()\n")
        self.repo.commit("deferred")
        code, lines = failures(self.repo, "ios")
        self.assertEqual(lines, [])

    def test_criterion_an_empty_tag_does_not_excuse(self):
        self.repo.write("Sources/StrategyUI/StrategyMapView.swift", SWIFT_VIEW.replace("/// The map.", "/// not-mounted-yet:"))
        self.repo.commit("empty tag")
        code, lines = failures(self.repo, "ios")
        self.assertEqual(len(lines), 1, lines)

    def test_criterion_a_helper_used_where_declared_is_reached(self):
        self.repo.write("Sources/StrategyUI/Bits.swift",
                        SWIFT_VIEW + "public struct Host: View { public var body: some View { StrategyMapView() } }\n")
        self.repo.write("Sources/App/Views/Shell.swift", "struct Shell: View { var body: some View { Host() } }\n")
        self.repo.commit("helper")
        code, lines = failures(self.repo, "ios")
        self.assertEqual(lines, [])

    def test_criterion_a_non_public_view_is_not_judged(self):
        self.repo.write("Sources/StrategyUI/Inner.swift", "struct Inner: View { var body: some View { Text(\"\") } }\n")
        self.repo.commit("internal")
        code, lines = failures(self.repo, "ios")
        self.assertEqual(lines, [])


class KotlinAndWebUnreachedViewTests(unittest.TestCase):
    """The unit, without git: the module's own reader over in-memory files."""

    class Paths:
        def __init__(self, classes):
            self.classes = classes

        def classify(self, path):
            return self.classes.get(path, "source")

    def test_criterion_kotlin_screen_reached_only_by_a_preview_fails(self):
        texts = {
            "app/src/main/java/app/ui/HomeScreen.kt": "@Composable\nfun HomeScreen() {}\n\n@Preview\n@Composable\nfun HomeScreenPreview() { HomeScreen() }\n",
        }
        paths = self.Paths({k: "ui" for k in texts})
        out = uv.failures_for("android", paths, list(texts), dict(texts))
        self.assertEqual([(p, l) for p, l, _ in out], [("app/src/main/java/app/ui/HomeScreen.kt", 2)])
        texts["app/src/main/java/app/Nav.kt"] = "fun graph() { composable(\"home\") { HomeScreen() } }\n"
        paths = self.Paths({"app/src/main/java/app/ui/HomeScreen.kt": "ui"})
        self.assertEqual(uv.failures_for("android", paths, list(texts), dict(texts)), [])

    def test_criterion_web_component_reached_only_by_a_story_fails(self):
        texts = {
            "src/components/Banner.tsx": "export function Banner() { return <div/> }\n",
            "src/components/Banner.stories.tsx": "export const Primary = () => <Banner />\n",
        }
        paths = self.Paths({"src/components/Banner.tsx": "ui_lib", "src/components/Banner.stories.tsx": "gallery"})
        out = uv.failures_for("web", paths, list(texts), dict(texts))
        self.assertEqual([(p, l) for p, l, _ in out], [("src/components/Banner.tsx", 1)])
        texts["src/screens/Home.tsx"] = "export function Home() { return <Banner /> }\n"
        paths = self.Paths({"src/components/Banner.tsx": "ui_lib", "src/components/Banner.stories.tsx": "gallery", "src/screens/Home.tsx": "ui"})
        out = uv.failures_for("web", paths, list(texts), dict(texts))
        self.assertEqual([p for p, _, _ in out], ["src/screens/Home.tsx"])   # Home itself is on no route

    def test_criterion_a_route_table_entry_counts(self):
        texts = {
            "src/screens/Home.tsx": "export function Home() { return <div/> }\n",
            "src/routes.ts": "export const routes = [{ path: '/', component: Home }]\n",
        }
        paths = self.Paths({"src/screens/Home.tsx": "ui"})
        self.assertEqual(uv.failures_for("web", paths, list(texts), dict(texts)), [])

    def _web(self, texts, classes):
        paths = self.Paths(classes)
        return [p for p, _, _ in uv.failures_for("web", paths, list(texts), dict(texts))]

    def web_project(self):
        repo = Repo()
        self.addCleanup(repo.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(repo.path)
        return repo

    def test_web_route_follows_inherited_alias_and_prefers_the_specific_mapping(self):
        repo = self.web_project()
        repo.write("tsconfig.json", {"extends": "./tsconfig.base"})
        repo.write("tsconfig.base.json", {"compilerOptions": {"paths": {
            "~/*": ["src/*"], "~/ui/*": ["src/components/*"], "~menu": ["src/menu/index.ts"]}}})
        texts = {
            "src/app/page.tsx": "export { default } from '~menu'\n",
            "src/menu/index.ts": "const lazy = () => import('~/ui/Panel.js')\n",
            "src/components/Panel.tsx": "export function Panel() { return null }\n",
            "src/ui/Panel.tsx": "export function OtherPanel() { return null }\n",
        }
        self.assertEqual(uv.web_reachable_files(texts), set(texts) - {"src/ui/Panel.tsx"})

    def test_web_route_follows_workspace_exports_without_marking_the_whole_package_reached(self):
        repo = self.web_project()
        repo.write("packages/ui/package.json", {"name": "@demo/ui", "exports": {
            ".": "./src/root.ts", "./panel": "./src/Card.tsx"}})
        texts = {
            "src/app/page.tsx": "import '@demo/ui'\nimport '@demo/ui/panel'\n",
            "packages/ui/src/root.ts": "export const value = 1\n",
            "packages/ui/src/Card.tsx": "export function Card() { return null }\n",
            "packages/ui/src/Orphan.tsx": "export function Orphan() { return null }\n",
        }
        self.assertEqual(uv.web_reachable_files(texts), set(texts) - {"packages/ui/src/Orphan.tsx"})

    def test_web_type_only_imports_and_comments_do_not_mount_components(self):
        texts = {
            "src/app/page.tsx": "import type { Model } from '../OnlyType'\n// import '../Comment'\n",
            "src/OnlyType.tsx": "export function OnlyType() { return null }\n",
            "src/Comment.tsx": "export function Comment() { return null }\n",
        }
        self.assertEqual(uv.web_reachable_files(texts), {"src/app/page.tsx"})

    def test_criterion_app_router_page_reaches_a_component_two_hops_away(self):
        texts = {
            "src/app/page.tsx": "import { cards } from '@/lib/registry'\nexport default function Page() { return cards.length }\n",
            "src/lib/registry.ts": "import { Card } from '../components/Card'\nexport const cards = [Card]\n",
            "src/components/Card.tsx": "export function Card() { return <div/> }\n",
            "src/components/Barrel.ts": "export * from './Card'\n",
        }
        classes = {"src/app/page.tsx": "ui", "src/components/Card.tsx": "ui_lib"}
        self.assertEqual(self._web(texts, classes), [])

    def test_criterion_every_route_file_name_is_a_root(self):
        for name in ("layout", "template", "error", "not-found", "loading", "global-error"):
            path = f"app/{name}.tsx"
            self.assertEqual(self._web({path: "export default function Thing() { return null }\n"}, {path: "ui"}), [], name)
        self.assertEqual(self._web({"pages/index.tsx": "export default function Home() { return null }\n"}, {"pages/index.tsx": "ui"}), [])
        self.assertEqual(self._web({"src/main.tsx": "export function Shell() { return null }\n"}, {"src/main.tsx": "ui"}), [])

    def test_criterion_a_component_file_nothing_imports_is_still_reported(self):
        texts = {
            "src/app/page.tsx": "export default function Page() { return null }\n",
            "src/components/Orphan.tsx": "export function Orphan() { return <div/> }\n",
        }
        classes = {"src/app/page.tsx": "ui", "src/components/Orphan.tsx": "ui_lib"}
        self.assertEqual(self._web(texts, classes), ["src/components/Orphan.tsx"])

    def test_criterion_not_mounted_yet_still_suppresses_on_web(self):
        texts = {"src/components/Orphan.tsx": "// not-mounted-yet: W1 — later\nexport function Orphan() { return <div/> }\n"}
        self.assertEqual(self._web(texts, {"src/components/Orphan.tsx": "ui_lib"}), [])

    def test_criterion_python_has_nothing_to_judge(self):
        self.assertEqual(uv.failures_for("python", self.Paths({}), ["app/views.py"], {"app/views.py": "class X: pass\n"}), [])

    def test_criterion_the_gallery_class_is_ordered_after_tests(self):
        signatures, paths = cr.load_tables("ios")
        self.assertEqual(paths.classify("Sources/StrategyUI/MapEntries.swift"), "gallery")
        self.assertEqual(paths.classify("Tests/UITests/MapEntries.swift"), "tests")
        self.assertEqual(paths.classify("Sources/App/Views/Home.swift"), "ui")
        self.assertIn("unreached-view", {s["id"] for s in signatures})


if __name__ == "__main__":
    unittest.main()
