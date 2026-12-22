# Architecture and code

*Last updated: 2026-12-22*

Read this when a task adds, moves or reviews code, especially during a restructure. Platform behaviour applies to type A only. Backends use `types/backend-service.md`.

## Callable work that is deliberately deferred

Leave an unused idea out of production code. When a needed operation is optional and the builder has deferred it, isolate only that missing effect. Keep the current feature callable. Give the operation a documented result that distinguishes absence from failure, disabled behaviour, queued work and success. Use an exhaustive result type when available. Check the result at every caller. Do not silently change a published contract. Use a compatible internal boundary or hold the affected work if compatibility is impossible. [check: review]

For MOD-14 use a named function, put `@deferred missing effect | caller behaviour` in its documentation and return only the distinct `notImplementedYet` case. A genuinely empty implementation such as an optional callback needs `@no-op reason`. It must already fulfil its entire contract. Neither marker grants permission to omit required work or bypass a denial, privacy, payment, safety or durability requirement. [check: review]

## Choose the simplest design that meets the need

- **Separate outcomes from implementation.** Trace an affected operation from its caller to its visible and stored effects. Check the agreed behaviour, permissions, timing and failure recovery against the product decision and actual consumers. An existing job, table or helper alone proves no requirement. [check: review]
- **Compare a simpler option.** For a new or retained layer, queue, duplicate write or background refresh, identify a failure the simpler option would cause. Use evidence such as an affected caller, a recovery test or a measured limit. Keep a required module boundary even if an import across it would take fewer lines. [check: review]
- **Check the whole change.** Review the cumulative diff from the agreed starting revision. Follow indirect dependencies through registration, database triggers and workers. Show what happens when an optional capability is absent, including work already queued. Remove obsolete paths once consumers and stored data are safe. [check: review]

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
- **Investigate failures.** Reproduce the problem and fix its cause within scope. Use [Working style](01-working-style.md) if an unresolved decision blocks the fix. Record approved platform deviations in the plan. [check: scan:native-pattern, process]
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
