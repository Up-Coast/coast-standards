## Modules (MOD)

Why, with every source and where practitioners disagree: [Research: modular architecture](https://github.com/Up-Coast/coast-engineering-standards/blob/main/docs/research/modular-architecture.md).

- **MOD-1** Split every project into modules, each named for what it does. A project with no modules gets an advisory on every push, never a refusal. [check: advisory:no-modules, review]
- **MOD-2** Each module owns one responsibility and is closed by default. Name its supported operations, inputs, outputs, errors and permission requirements. Expose only that deliberate public API. Keep implementation types, storage and helpers private to the module. Verify from a consumer that the API works and that reaching an internal detail fails. Folder names and a passing scan alone cannot prove separation. [check: review]
- **MOD-3** Other modules use a module only through its interface (its front door), never a file or type inside it. [check: scan:import-matrix]
- **MOD-4** A module's implementation depends only on other modules' interfaces, never on another module's implementation. [check: scan:import-matrix]
- **MOD-5** No dependency cycles between modules, direct or indirect; break one with a lower shared module or an interface. [check: scan:import-matrix]
- **MOD-6** The app is the composition root: it alone wires implementations to interfaces (dependency injection) and composes screens; a module never knows another module's screens, and nothing imports the app. [check: scan:import-matrix, review]
- **MOD-7** Business modules call each other through interfaces and use events for reactions (MOD-13 names the mechanisms). [check: review]
- **MOD-8** Shared lower modules (design system and theme, utilities, truly common strings, data and services behind their own interfaces) never depend on a feature module or the app. [check: scan:import-matrix]
- **MOD-9** Code used by one feature stays in that feature; it moves to a shared module only when a second feature needs it. [check: review]
- **MOD-10** Basics and theme modules hold no business logic; a reviewer judges this, no check can. [check: review]
- **MOD-11** Split a module into an interface and an implementation where another module needs its interface; a module nothing else depends on needs no split, because each split costs build configuration. [check: review]
