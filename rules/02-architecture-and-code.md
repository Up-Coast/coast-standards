# Architecture and code

Read this when a task adds or moves code, modules or names. Platform behavior applies to type A only; backends use `types/backend-service.md`.

## Layering

- **Code lives in its layer:** views display, view models prepare, services hold business rules, repositories access data. The UI never touches storage. [check: scan:layer-import, review]
- **Why services:** swappable, testable implementations. [check: context]
- **Data is grabbed one way.** Only repositories touch the database. [check: scan:layer-import, scan:import-matrix]
- **Modules connect only through designed interfaces.** Each module's public interface is designed around what it does, as if it were published as a public API. Other modules use only that interface; an implementation depends only on other modules' interfaces; there are no cycles, direct or indirect; the app is the composition root that wires implementations in and composes screens. The platform rules file's Modules section (MOD) has the rules, and [Research: modular architecture](../docs/research/modular-architecture.md) has the reasons and sources. [check: scan:import-matrix]

## What a caller can rely on

- **Keep public contracts compatible.** Identify callers and preserve their agreed inputs, outputs, errors, authorization, privacy, side effects and retry behaviour. Include stored events and older clients. For a deliberate break, record the owner’s decision, affected callers, migration and recovery. Revoke unsafe access promptly. [check: review, process]
- **Prove compatibility at the boundary.** Run affected consumer checks even when the exported names are unchanged. See [Protect module APIs](../docs/module-contracts.md). [check: review]

## Granularity

- **Modularize everything.** Every project is split into modules, small and decoupled, each with a designed interface. [check: advisory:no-modules, advisory:type-size, review]
- **SRP to the class level:** many small classes and functions. Size warnings never fail the build. [check: advisory:type-size, review]
- **No speculative abstraction (YAGNI).** An interface needs a real substitute or a module seam. [check: review]

## Platform behavior

- **Native/platform-standard first.** Use the platform for navigation, state, modals, windowing and wiring. Route through one shared router (DRY-5). Never assemble native controls into a workaround. [check: scan:native-pattern]
- **Never chase workarounds.** On an unexplained failure, confirm it and ask. Name approved deviations in the plan. [check: scan:native-pattern, process]
- **Reactive state (Coast Engineering Standards decision):** publish anything that changes on screen or outlives a call through the observation system; never poll or refresh manually. [check: review]
- **Responsive layout:** platform layout, no fixed screen sizes, unless a fixed canvas is written down. [check: advisory:fixed-screen-size, review]
- **Never block a thread.** Nothing blocking runs from the UI. [check: scan:blocking-call]
- **No crash on bad input.** Show typed errors; assert only programmer errors. Tie background work to its parent. [check: review]

## Naming, comments, and honesty

- **No abbreviations or shortcuts in names.** Use standard terms that match the code's role. [check: review]
- **No inline comments** unless explaining something non-obvious. [check: ratchet:inline-comment]
- **Document every public type and operation.** Use a native documentation comment. Describe inputs, constraints, results, failures, permissions and side effects as applicable. The scanner checks for a comment on recognized public declarations. A reviewer checks accuracy. [check: scan:doc-comments, review]
- **Document named internal functions and methods too.** A concise statement of purpose or an important invariant is enough for a small helper. Keep one overview per module in `MODULE.md` or its existing README. Include public operations, consumers, effects and verification. See [Document a project](../docs/project-documentation.md). [check: review]
- **Zero new compiler warnings + clean linter run** on every change: SwiftLint, ktlint/Android lint, ESLint/Prettier with strict TypeScript, ruff/mypy. [check: tool:warnings-as-errors]

## DRY mechanics (the how of priority rule 1)

- **Reuse comes first:** use an existing key, token or component and say so. Review rejects near-duplicates. [check: review]
- **Creation must be justified:** state why nothing existing fits. [check: review]

## Boundaries the build system enforces

- **Enforce module boundaries.** A forbidden import fails compilation (SwiftPM, Gradle) or the module check (`import-matrix`), which also searches for the cycles a web, React Native or Python build allows. [check: scan:import-matrix]
- **Why this matters beyond tidiness:** agents learn module APIs, not code. [check: context]
- **And it draws the line of responsibility.** Each module has one owner. Use its API, never its internals or code; ask its owner for changes. [check: context]
- **Enforcement is structural, not detection-only.** Make unauthorized changes impossible; detection is a backup. [check: process]

## Granularity, with numbers

A type warns above **300 lines** or **7 initializer-injected dependencies**. Advisory only; limits live in config agents cannot edit. [check: advisory:type-size]

## Prove it runs before building it out

- **The first task of a feature is a runnable spike.** [check: process]
- **Flag data and external dependencies in the plan, before writing code.** List datasets, services, licences and accounts with sourcing options, effort and a recommendation. [check: process]

## No silent rework, no silent stalls

Every automatic re-run has a budget, is visible and is recorded. At any attempt, authority or write limit, fail loudly with the full log. Never stall or loop spending money unseen. [check: process]

---

[← All rules](README.md) · [Documentation](../docs/README.md)
