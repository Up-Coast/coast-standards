# Research: modular architecture

*Last updated: 2026-12-20*

This page records what practitioners and platform owners publish about splitting an application into modules. It is the source behind the module rules (MOD) in every platform rules file, A-2, Python's ARCH-2, [Architecture and code](../../rules/02-architecture-and-code.md) and [Backend service](../../rules/types/backend-service.md).

It reports findings. It does not argue for the standard. An adopter, or an adopter's AI coding agent, can weigh the findings, compare them with the standard's position at the end, and recommend to its own team whether to follow the standard as written.

All sources were read on 2026-12-20 unless a row says otherwise. Quotes are exact. Rows marked "read via summary" were not read at the primary source.

## Why this research was done

An audit of a modular-monolith web application found it layered but not separable:

- no list of its modules;
- central lists of features written by hand;
- about 800 imports reaching inside other modules' services;
- 10 pairs of modules that depended on each other in both directions;
- about 330 files that belonged to no module.

The standards had let this happen. The old A-2 ("features depend on domain abstractions, never on each other") contradicted rule 02 ("use its API, never its internals"). The old import check had no cycle search, read no non-relative import (so none of a web application's `@/` imports), and could not see Xcode application projects. On web and iOS it judged almost nothing.

## Mobile: Android

| Source | What it says |
|---|---|
| [Now in Android, Modularization learning journey](https://github.com/android/nowinandroid/blob/main/docs/ModularizationLearningJourney.md) (Google's reference application) | "A feature's `impl` should only depend on another feature's `api` module." "A feature's `api` module should not depend on another feature's `api` or `impl` module." `settings.gradle.kts` declares `:feature:*:api` and `:feature:*:impl` pairs. Core modules are data, database, network, model, ui, designsystem and common. Core never depends on a feature. "If a class is used by only one feature, keep it in that feature." |
| [Square (Block), Metro migration at Square Android](https://engineering.block.xyz/blog/metro-migration-at-square-android) | About 6,700 modules. Each feature has `:public`, `:impl-real` and `:impl-fake` modules. The split "enforces dependency inversion". An implementation module never depends on another implementation module. |
| [Cash App moves to Metro](https://code.cash.app/cash-android-moves-to-metro) | About 1,500 modules. Dependency-injection contributions are merged in the `:app` module. The project moved from Anvil to Metro. |
| [Slack, Stabilize, modularize, modernize](https://slack.engineering/stabilize-modularize-modernize-scaling-slacks-mobile-codebases-2/) (iOS and Android) | Three kinds of module: Features, Services (an interface and an implementation) and Libraries at the bottom. Features depend only on other features' interfaces. The api/impl split is "very helpful to unwind circular dependencies". Slack does not split every feature, because each split adds build configuration cost. |
| Android developer documentation (platform reference) | `suspend` functions for one-shot work, `Flow` for streams, `StateFlow` from view models for UI state. Pass IDs, not objects, between features. Navigation is the mediator between features. `LiveData` is not deprecated, but `Flow` is advised. Each module keeps its own `res/values/strings.xml`, with non-transitive `R` classes and a `resourcePrefix`. |

## Mobile: iOS

| Source | What it says |
|---|---|
| [Tuist, The Modular Architecture](https://tuist.dev/en/docs/guides/features/projects/tma-architecture) | Each module has the targets Feature, FeatureInterface, Tests, Testing and Example. "When a module depends on another module, it declares a dependency against its interface target." This "prevents the implementation of a module to be coupled to the implementation of another module". |
| [Airbnb, building large-scale iOS apps](https://www.infoq.com/news/2021/11/building-large-scale-ios-apps) (read via summary) | About 1,500 modules, with feature interface modules. Buck visibility rules hold the boundaries. |
| [Uber, plugins](https://www.uber.com/blog/plugins/) | Features attach at plugin points. A parent never references a child's implementation. |
| [Point-Free, isowords](https://github.com/pointfreeco/isowords) | One Swift package with many modules. Interfaces are dependencies written as structs of closures, not protocols. |
| Swift Package Manager and Gradle | Both refuse a dependency cycle between modules at build time. The fix is a lower shared module both can depend on. |
| Apple developer documentation (read as the documentation's JSON) | Combine is not deprecated. For UI state Apple now recommends Observation and `@Observable` (iOS 17 and macOS 14 or later), with a migration guide from `ObservableObject`. `AsyncSequence` and `AsyncStream` serve streams and are "well-suited to adapt callback- or delegation-based APIs". `async`/`await` serves one-off work. `NotificationCenter` serves broadcasts, with an async `notifications(named:)`. Combine still fits where Foundation hands out publishers. A package keeps its localized resources and looks them up with `Bundle.module`. |

## Mobile: React Native

| Source | What it says |
|---|---|
| [React Native, Use a framework to build React Native apps](https://reactnative.dev/blog/2024/06/25/use-a-framework-to-build-react-native-apps) | "As of today, the only recommended community framework for React Native is Expo." |
| Expo Router documentation | File-based routes in the `app/` folder. |
| [Expo, Work with monorepos](https://docs.expo.dev/guides/monorepos/) | An `apps/` folder and a `packages/` folder as package-manager workspaces. |
| [Shopify, Back to native](https://shopify.engineering/back-to-native) | Shopify announced moving its mobile apps back to native code, because coding agents cut the cost of keeping separate platforms. The same post calls React Native excellent. |

## Web front end

| Source | What it says |
|---|---|
| [bulletproof-react, Project structure](https://github.com/alan2207/bulletproof-react/blob/master/docs/project-structure.md) | "It might not be a good idea to import across the features." "Instead, compose different features at the application level." Enforced with the ESLint rule `import/no-restricted-paths`. |
| [Feature-Sliced Design, Layers](https://feature-sliced.design/docs/reference/layers) and [Public API](https://feature-sliced.design/docs/reference/public-api) | Slices on one layer cannot know about each other by default. A slice's public API is the gatekeeper. A narrow cross-import, `A/@x/B`, is sanctioned on the Entities layer only. |

## Server: modular monoliths

| Source | What it says |
|---|---|
| [Kamil Grzybek, Modular Monolith with DDD](https://github.com/kgrzybek/modular-monolith-with-ddd) | "Modules communicate each other only asynchronously using Events Bus - direct method calls are not allowed" |
| [Milan Jovanović, Modular monolith communication patterns](https://www.milanjovanovic.tech/blog/modular-monolith-communication-patterns) (published 2023-08-05) | Synchronous calls couple modules more. Asynchronous messages decouple them, at the cost of the machinery that carries the messages. |
| [Spring Modulith, Fundamentals](https://docs.spring.io/spring-modulith/reference/fundamentals.html) and [Events](https://docs.spring.io/spring-modulith/reference/events.html) | Other modules may use only a module's API packages. No cycles. Events are part of a module's API. The event publication registry is written in the business transaction. |
| [microservices.io, Transactional outbox](https://microservices.io/patterns/data/transactional-outbox.html) | A message written to an outbox table in the same transaction is "guaranteed to be sent if and only if the database transaction commits". Consumers must be idempotent. |
| [Next.js, `after`](https://nextjs.org/docs/app/api-reference/functions/after) | `after` runs work after the response, best effort. It is not for work that must complete. |
| [PostgreSQL, NOTIFY](https://www.postgresql.org/docs/current/sql-notify.html) | A notification is not kept for a listener that is not connected. |
| [import-linter, Independence contracts](https://import-linter.readthedocs.io/en/stable/contract_types/independence/) (Python) | Independence contracts "check that a set of modules do not depend on each other". |

## Localization

| Source | What it says |
|---|---|
| Practitioner sources above | None of them says where a module's strings live. |
| Platform tools | Each platform supports per-module strings: a Swift package's `Localizable.xcstrings` read with `Bundle.module`, an Android module's own `res/values/strings.xml`. |
| [i18next, Namespaces](https://www.i18next.com/principles/namespaces) | "One namespace per page or feature", and a common namespace for labels such as Save and Cancel. |

## Enforcement

| Source | What it says |
|---|---|
| [Shopify, A Packwerk retrospective](https://shopify.engineering/a-packwerk-retrospective) | Mechanical public/private enforcement produced "endless poorly-documented public code". Interfaces need to be designed on purpose. Dependency direction and the absence of cycles matter most. Prove a boundary by running code. |

## Where the sources disagree

- **May one feature call another?** Mobile practitioners (Now in Android, Square, Slack, Tuist) let a feature call another feature's interface. Web front-end references (bulletproof-react, Feature-Sliced Design) forbid imports across features and compose features at the application level.
- **Calls or events between server modules?** Grzybek allows events only. Spring Modulith and Jovanović allow direct calls through an API as well as events.
- **Split every module into interface and implementation?** Now in Android, Square and Tuist split by default. Slack splits only where it pays for its build cost.

## Gaps

- Airbnb's original post returned HTTP 403. Only a summary was read.
- Point-Free's paid episodes were not read.
- Square's 2019 "Android at Scale" slides were not read.
- No practitioner source was found that warns explicitly against business logic in core modules. The nearest are Now in Android's "If a class is used by only one feature, keep it in that feature" and Slack's Libraries layer at the bottom.

## The position the standards take

The owner of the standards approved this position on 2026-12-20. It is stated here so a reader can compare it with the findings above.

- Each module owns a public interface designed around what it does, as if it were published as a public API. It does not expose every function.
- A module's implementation depends only on other modules' interfaces, never on their implementations.
- No dependency cycles.
- The app is the composition root. It wires implementations to interfaces (dependency injection) and composes screens and pages. Modules never know each other's screens.
- Business modules call each other through interfaces, and use events for reactions.
- Shared lower modules (design system and theme, utilities, truly common strings, and data and services behind their own interfaces) never depend on features.
- Code used by one feature stays in that feature.
- The interface/implementation split is made where another module needs it, not for every module, because each split has a build cost (Slack).
- Every project is split into modules.

This applies on every platform, Android included. On the disagreement above, it takes the mobile practitioners' side for business calls (through an interface) and the web references' side for screens (composed by the app). On the server question it takes Spring Modulith's side: calls through an interface, and events written in the same transaction for reactions that must happen.

---

[← All rules](../../rules/README.md) · [Documentation](../README.md)
