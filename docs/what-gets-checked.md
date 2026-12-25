# What gets checked

*Last updated: 2026-12-25*

A summary of what the checks look for. The exact rules for your platform are in your project's `docs/domain-rules.md`. Each rule there names the check that enforces it.

## Swift screens and storage

On iOS and macOS, `layer-import` groups Swift files using the module check's target map. If one file declares a screen, the check looks for database access throughout that target, including helpers with unrelated names. It also checks for common public and package-visible database handles, identifier aliases and framework re-exports. A record named `ReceiptRow` alone does not make its target a screen.

Keep the storage implementation in its own target. A screen can consume a designed service API. When a separate interface target exists, import it and let the app wire the implementation. A module import alone does not establish which operations a caller used. Verify the contract and compile a consumer that can call the API but cannot access storage internals.

Use the [storage target list](options.md#swift-storage-ownership) to restrict non-UI targets too. Without a list, separate headless targets can each open a database. A pass does not establish that the project has a single storage owner.

You can declare a value in one target and add its database conformance in another. For example, `Domain` can declare a plain `GapCard` value while `Records` adds `extension GapCard: FetchableRecord`. The check looks across project targets for the type declaration, including unchanged files. If two targets declare the same name, qualify the type with its module, such as `Domain.GapCard`.

An extension of a known SwiftUI view still counts as UI. For unresolved types the check uses the suffixes `View`, `Screen`, `Sheet`, `Panel` and `Card` as clues. Outside recognized modules the check retains file and folder hints. Custom target layouts, implicit access and aliases require review. Confirm actual target membership, live updates and error paths. Run the [preflight](quickstart.md#5-review-the-changes) before expensive verification.

## Text and translation

- User-facing text typed into a screen instead of a strings file.
- Sentences glued together from pieces (`"You have " + n + " items"`). These cannot be translated.
- Plurals handled by hand (`count == 1 ? "item" : "items"`).
- Text upper-cased in code instead of in the design.
- More than one strings file per language in a module. Each module owns its own catalog.
- Strings-file keys that are English sentences instead of names.

## Unfinished functions

The `unfinished-function` check inspects changed named functions for common empty bodies, placeholders and inconsistent deferral markers. A [declared deferral](project-documentation.md#identify-deferred-work) has a distinct result. A reviewer verifies approval, actual effects and caller behaviour. Use the project reference to find older cases across the working tree.

## Modules

The module check (`import-matrix`) checks imports it can resolve between the modules it finds.

- A module is used only through its front door: a folder's `index` or `server` file, a package's `exports`, a Python package itself. Importing a file inside another module is refused.
- An implementation never imports another module's implementation where that module has an interface (a Swift `<Name>Interface` target, a Gradle `api` module). Only the app does.
- No dependency cycles between modules. Swift packages and Gradle refuse a cycle themselves; on web, React Native and Python the check searches for them.
- Nothing imports the app. The app (the route tree, the app target, the entry point) is where modules are connected.
- A shared module (design system, theme, utilities, common strings) never imports a feature module.

It finds modules among the files git lists for the project: tracked files, plus new files that git does not ignore. Build output and dependency checkouts that `.gitignore` names are never read as modules.

It reads relative imports, `tsconfig` `paths` aliases such as `@/`, workspace package names, Swift packages, Xcode app projects, Gradle modules and Python packages. Module kinds come from conventions (folders under `modules/` or `features/`, workspace packages, Swift targets, Gradle module paths); `.coast-eng-standards/module-kinds.json` corrects them ([Options](options.md#other-project-files)).

A project with no feature module is not judged. Every push prints an advisory (`no-modules`) instead, never a refusal. The reasons behind these rules, with every source: [Research: modular architecture](research/modular-architecture.md).

### Web routes and imports

The web route and module checks follow relative paths, TypeScript aliases and local workspace package entries. An exact alias takes precedence over a wildcard. Among wildcard prefixes, the longest match wins. The conventional `@/` fallback checks `src/` and then the project root when no alias matches.

An `import type` or `export type` statement creates a module dependency. It cannot make a component reachable from a route. A reachable file still needs a product walkthrough to confirm that the component appears.

### Next.js server entries

Add `import "server-only"` to each public `server.ts` or `index.server.ts` entry, including those in shared modules. The module check looks for a side-effect import. A comment, a type import or a dynamic import cannot protect the entry.

This check applies to web packages that list `next` in dependencies, devDependencies or peerDependencies. It covers the JavaScript and TypeScript variants except explicit CommonJS files (`.cjs`, `.cts`). Run the Next.js production build to catch a Client Component reaching a protected entry through another file. Review computed imports and packages outside the detected app separately.

### Check which files the module check sees

On web or React Native, run this from the project root. Replace `web` with `react-native` for Expo.

```bash
python3 .coast-eng-standards/checks/import_matrix.py --platform web --inventory
```

Compare the JSON with your module map before relying on a passing check.

| Field | What to check |
|---|---|
| `judged` | `false` means no feature module or interface was found. The module check is advisory only. |
| `unassigned` | These source files have no owner in the scan. The check misses imports to and from them. |
| `modules` | Each root lists its `kind` and `files`. The check cannot detect a cycle between two folders grouped under one root. |
| `front_doors` | Other modules may import these entry files. An empty list means no entry was found. `null` means the root has no entry restriction. |

Shared modules under `modules/` or `features/`, shared workspace packages and explicitly declared shared roots have public entry points. Other modules must use those entries. A shared module also cannot import a feature. The name `persistence` defaults to shared.

The check groups loose source folders such as `src/lib`, `src/strings` and `src/components` as shared. Their files can be imported individually. If `src/lib` contains separate modules, a person can declare their roots in [module-kinds.json](options.md#declare-module-roots-on-web-and-react-native). Check the inventory again.

The inventory reports file ownership only. It excludes tests, declarations ending in `.d.ts` and other files outside the scan. A computed import path can still escape detection. Run the import check separately.

```bash
python3 .coast-eng-standards/checks/import_matrix.py --platform web
```

## Design consistency

- Colours, font sizes and spacing typed into views instead of taken from the theme file. Spacing has a baseline: existing cases are counted, new ones refused.
- A second theme file.
- Fixed text sizes that ignore the user's accessibility settings.
- Layouts sized for one screen (advisory).

## Security

- Secrets in code: API keys, tokens, private keys, passwords.
- Secret-shaped files (`.env`, `.p12`, `.pem`, keystores) and data files added to the repo.
- Plain `http://` addresses.
- Raw HTML injected into a page.
- `eval` and similar.
- Shell commands or database queries built from strings.
- Scripts loaded from a CDN.
- Android components exported without a permission.
- Personal data in logs (email, phone, address, card numbers).

## Code quality

- A missing doc comment on a public function or type.
- New compiler warnings. The build treats warnings as errors, or compares against your baseline.
- New duplicated code.
- Force-unwraps and unsafe casts (Swift), unsafe null calls (Kotlin), unhandled promises (TypeScript), loose typing (TypeScript, Python).
- Blocking calls on the main thread.
- Views that import the database, and view models that import UI frameworks.
- Types and files that are too large (advisory).
- Money stored as floating point (advisory).
- Hand-built versions of things the platform provides: tab bar, picker, router, search field, progress bar, password hashing.

## Tests

- A test that does not name the acceptance criterion it proves.
- Tests that reach the real network.
- Common patterns in added code that skip, disable, focus or trivially pass tests. The scanner cannot tell whether an assertion was removed or a changed expected value is correct.

The optional [contract guard](module-contracts.md) compares approved evidence and can run an independent verifier on a clean candidate. It takes explicit paths and commit IDs.

## Environment

- Hardcoded branch names, absolute paths, `localhost` ports and hostnames outside the config file.
- Retired words in copy and docs (for example, "guarantee").

## Process

- A commit message must have a subject line under 100 characters.
- On GitHub, the default branch protection check looks for a pull request rule, deletion and force-push protection, and an empty bypass list. A project can have zero required GitHub approvals and run its checks locally. Review still follows the project's process.
- Claude Code can run the finish-time check automatically. Other editors can run it explicitly. A timeout is unverified.
- The whole test suite and the whole type check run once per set of commits. After that, only what failed and what changed run.
- The Claude Code deploy hook checks for a request in the latest message. Other tools need their own permissions.

## What a machine does not check

About half the rules need a human or AI reviewer. Examples: is a name accurate, is an abstraction premature, does an error message tell the truth, was the design followed. These are marked "review" in your rules file, so nobody mistakes them for enforced rules.
