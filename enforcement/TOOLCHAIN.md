# The enforcement toolchain — pinned versions

*Last updated: 2026-09-16*

This page lists every program the pre-push hook (`enforcement/hooks/pre-push`) runs, with the version it was checked against.

- Nothing is downloaded at run time. If a program is missing, the hook stops the push and prints the install command.
- The hook's error messages name the same versions as this table.
- If jscpd is not on `PATH`, the hook tries `npx --no-install jscpd`, or set `JSCPD_BIN` to the binary.
- Change a row only after checking the tool's own documentation again.

| Tool | Pinned version | Install | Checked against (primary source) | Used for |
|---|---|---|---|---|
| jscpd | **5.1.2** | `npm install -g jscpd@5.1.2` (the npm package wraps a prebuilt Rust binary per platform: `jscpd-darwin-arm64`, `jscpd-darwin-x64`, `jscpd-linux-*`, `jscpd-windows-*`) | The binary's own `jscpd --help` (5.1.2, run 2026-09-04), and `docs/rust.md` in the jscpd repository, https://github.com/kucherenko/jscpd/blob/master/docs/rust.md. The package's README.md (npm `jscpd@5.1.2`) links to that page for "Full options". | `tool:jscpd` — the duplicated-code check |
| swiftlint, swift-format | the Mac's current | `brew install swiftlint swift-format` | — | lint and format checks (ios, macos) |
| gh | the Mac's current | `brew install gh` | GitHub REST: `GET /repos/{owner}/{repo}/rulesets`, `GET /repos/{owner}/{repo}/rulesets/{id}` | `tool:gh-ruleset` — a read-only check of the branch protection ruleset; skipped with a note when `gh` is not installed |
| detekt (gradle plugin), ktlint | the project's | `brew install ktlint`; detekt through the Gradle plugin | — | lint and format checks (android) |
| tsc, eslint, prettier | the project's `node_modules` (`npx --no-install`) | `npm install` | — | typecheck, lint and format checks (react-native, web) |
| ruff, mypy, pytest | the environment's | `pip install ruff mypy pytest` | — | lint, types, format and test checks (python) |

## jscpd 5.1.2 — the flags the hook uses

Descriptions are quoted from `jscpd --help` of the pinned binary. `docs/rust.md` in the jscpd repository uses the same words.

| Flag | What the tool says | How the hook uses it |
|---|---|---|
| `--min-tokens <MIN_TOKENS>` | *"Minimum number of tokens to consider a duplicate"* | 50, the README default and the value in the design (enforcement/README.md §5.3). |
| `--reporters json` with `--output <OUTPUT>` | The JSON report | `duplicates` lists every clone; the hook refuses when it is not empty and names each pair of places. There is no baseline: duplicated code is never carried (2.0.0). |
| `--ignore <IGNORE>` | *"File-level glob patterns to ignore, e.g. "**/node_modules/**" (comma-separated)"* | Skips the folders in the `jscpd_ignore` list in `enforcement/checks/layout.json` (dependencies, build output, the installed checks, and test code, which is not counted for duplication). |
| `--silent` | *"Do not write detection progress and result to console"* | Keeps the hook output short. |

jscpd respects `.gitignore` by default. `--no-gitignore` turns that off; the hook never uses it.

### Tested behaviour

`tests/test_hooks_and_adopt.py` proves it with the pinned binary: a clean tree passes, a copied block in the code is refused and named, and the same copied block in test files passes.
