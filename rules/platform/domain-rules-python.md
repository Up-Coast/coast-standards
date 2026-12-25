<!-- coast-standards-release: 4.11.0 -->
# Project rules

Your project's rules: edit, delete or add any; reviewers check every change against this file. Each rule ends with what checks it: `review` a reviewer, `scan:` the scanner refuses it, `ratchet:` a count that may only fall, `advisory:` reported only, `tool:`, `ruff` or `mypy` the pre-push hook, `process` the pipeline or a person. Write every rule so a reviewer can answer yes or no.

For Python backends and services (web APIs, data pipelines, workers, scripts); add the web rules for any browser frontend.

## Structure and modules (ARCH)

- **ARCH-1** Organize code as feature packages with designed public interfaces (the Modules section, MOD), not a flat pile of scripts. [check: review]
- **ARCH-2** Modules depend on each other only through designed interfaces, in one direction and with no cycles; the entry point wires them together ([why](https://github.com/Up-Coast/coast-engineering-standards/blob/main/docs/research/modular-architecture.md)). Modules are the project package's subpackages (`src/<pkg>/<module>/` or `<pkg>/<module>/`; the package root is the entry point), else the top-level packages; the state directory's `module-kinds.json` names a module's kind when the conventions do not. Python itself does not refuse a cycle; the module check does. [check: scan:import-matrix]
- **ARCH-3** Handlers (FastAPI, Flask, Django views) only parse and validate, then call business logic a worker, test or script could call. [check: review]
- **ARCH-4** Only the data-access layer touches the database; no raw queries or ORM sessions elsewhere. [check: scan:layer-import, review]
- **ARCH-5** One job per module or function; create a shared helper at its second real caller, not its first. A module-boundary seam is always justified. [check: advisory:type-size, review]
- **ARCH-6** Compute each derived value (score, total, status, threshold, rounding) in one place; never reimplement it in a second module. [check: tool:jscpd, review]
- **ARCH-7** Load and validate configuration from the environment or a config object at startup; no per-deployment module constants, no `os.environ` reads deep in feature code. [check: scan:env-literal, review]
- **ARCH-8** Never hardcode outside facts (branch, path, URL, port, tier, external names or limits); get them from their owner or their one configured place, through one shared function. [check: scan:env-literal]

<!-- shared-section: shared/modules.md -->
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
<!-- end shared-section -->

- **MOD-12** A module is a package: its `__init__.py` and `__all__` are its interface, and a name or submodule with a leading underscore is internal. Other modules import the package, never a submodule inside it. [check: scan:import-matrix, review]
- **MOD-13** Modules call each other's interfaces. A reaction that must happen is written to an outbox or job queue in the same transaction as the change and run by an idempotent handler. [check: review]

<!-- shared-section: shared/deferred.md -->
- **MOD-14** Trace required effects through the implementation and verify what the caller observes. Only an explicitly deferred optional effect may return `notImplementedYet`. Document `@deferred missing effect | caller behaviour` on that function. Handle the result explicitly. Never report a missing effect as saved, queued or successful. Remove the marker when the effect works and prove it through the caller. [check: scan:unfinished-function, review]
<!-- end shared-section -->

## Security (SEC)

- **SEC-1** All inbound and outbound traffic uses TLS; never disable certificate verification (`verify=False` or equivalent). [check: scan:plaintext-http]
- **SEC-2** Validate all outside data (bodies, query parameters, uploads, queue payloads, third-party responses, CSV and log ingestion) against a schema (Pydantic, marshmallow, dataclasses). [check: review]
- **SEC-3** Parameterize all SQL with bound parameters or the ORM, never formatting, f-strings or concatenation, migrations and analytics scripts included. [check: scan:sql-string-assembly]
- **SEC-4** Call subprocesses with an argument list; never `shell=True` on a command built from external data. [check: scan:shell-injection]
- **SEC-5** Never pass untrusted input to `eval`, `exec`, `pickle`, `yaml.load` (use `safe_load`) or anything that runs code or builds arbitrary objects. [check: scan:dangerous-eval]
- **SEC-6** Every endpoint authorizes the specific record by ownership or role, never by a hard-to-guess id. [check: review]
- **SEC-7** Use standard libraries (`hashlib`, `secrets`, `cryptography`) for encryption, hashing, tokens and security randomness, never `random` or a hand-rolled scheme; any stored password uses argon2, bcrypt or scrypt. [check: review]
- **SEC-8** Secrets (keys, tokens, database URLs, credentials) come from the environment or a secret store, never source, logs, errors, client tracebacks or fixtures. [check: scan:secret-literal]
- **SEC-9** Errors returned to callers never show stack traces, query text, file paths or library versions; debug mode is off in every deployed environment. [check: review]
- **SEC-10** Limit uploaded and ingested files by size and check type by content, not filename; store them outside served or executed directories, and confirm any path built from input resolves inside its intended directory. [check: review]
- **SEC-11** Pin dependencies in a lockfile, with hashes where supported; install from the official index and audit for known vulnerabilities in the build. [check: review]

## Data and persistence (DATA)

- **DATA-1** Every schema change is a version-controlled migration (Alembic or the framework's); never `ALTER TABLE` by hand on a live database. [check: review]
- **DATA-2** Never change the identifier of a migration that could have run anywhere; migrations only add, and check before adding, so a mismatched history repairs itself. [check: review]
- **DATA-3** Store and compute money as `Decimal`/`NUMERIC` or whole minor units, never `float`; every stored amount carries its currency. [check: advisory:money-float, review]
- **DATA-4** Store timestamps as timezone-aware UTC, converting only for display; never store a naive `datetime.now()`. [check: review]
- **DATA-5** Writes that belong together run in one transaction; a failure leaves nothing half-written. [check: review]
- **DATA-6** Paginate or limit any query that could return unbounded rows; no whole-table loads, no query per row where one query would do. [check: review]
- **DATA-7** Customer data, operational data, user content and credentials never enter version control; fixtures are synthetic or explicitly cleared. [check: scan:secret-literal, review]

## APIs and contracts (API)

- **API-1** Declare request and response shapes as schemas; generated API docs match the real contract. [check: review]
- **API-2** A breaking change to a published response shape is a new version; existing callers keep working or are migrated on purpose. [check: review]
- **API-3** Status codes reflect the real outcome, so callers can tell failures apart without reading the body. [check: review]
- **API-4** Rate-limit endpoints that cost money, send messages or change state, and make them idempotent where clients may retry. [check: review]
- **API-5** Third-party calls have explicit timeouts and defined failure behaviour; never wait without limit or swallow a failure. [check: review]

## Errors, logging, and observability (OBS)

- **OBS-1** Catch exceptions only where you can handle them; a bare `except:` or a failure-hiding `except Exception: pass` fails review. [check: review]
- **OBS-2** Logs are structured and levelled, and never hold secrets, credentials, tokens or personal data. [check: ratchet:pii-in-log, review]
- **OBS-3** Every background job, worker and scheduled task reports success and failure where a person will see it; a silent death is a defect. [check: review]
- **OBS-4** Keep user-facing messages (API error text, emails, notifications) in one place per module, never as literals in handlers. [check: scan:ui-string-literal]

## Concurrency and async (ASYNC)

- **ASYNC-1** Never run blocking calls (file I/O, `requests`, CPU-heavy work) in an event loop; send them to a thread pool, process pool or worker. [check: scan:blocking-call]
- **ASYNC-2** Protect mutable state shared across threads, tasks or processes, or design the sharing away; module-level mutable globals are not a cache. [check: review]
- **ASYNC-3** Long work a request starts runs in a queue or worker, not in the request. [check: review]

## Style, typing, and readability (STYLE)

- **STYLE-1** Code passes the project's formatter and linter (Black/Ruff or equivalent) in CI; per-file exemptions do not pile up, and formatting is never a review topic. [check: ruff, mypy]
- **STYLE-2** Public functions, methods and module boundaries are type-annotated and the type checker runs in CI; new code adds no untyped public interface. [check: mypy:strict]
- **STYLE-3** One name per concept across the codebase, in the project's vocabulary; never add a synonym. [check: review]
- **STYLE-4** Every public module, class and function has a docstring saying what it does and what callers must know; comments explain constraints, never restate code. [check: scan:doc-comments]
- **STYLE-5** Never use mutable default arguments (`def f(x=[])`). [check: ruff:B006]

## Testing (TEST)

- **TEST-1** Name the acceptance criterion in the test or its adjacent comment. [check: scan:test-criterion-tag]
- **TEST-2** Tests are deterministic and independent of run order, the clock, the network and local databases; fake outside services at an interface the code owns. [check: scan:hermetic-test]
- **TEST-3** Cover every required behaviour with a test that fails when it breaks. Reproduce each bug before fixing it. Reuse or extend existing tests that prove the outcome. [check: review]
- **TEST-4** Test transformation and scoring logic against known inputs and outputs, including missing fields, malformed rows and out-of-range values. [check: review]
- **TEST-6** Cover distinct responses from models, network services and files. Test each recovery decision where it occurs and verify the observable outcome. [check: review]
- **TEST-7** Exercise the affected API, command or flow through the built product. Verify results, persistent effects and recovery where applicable. Record the evidence. [check: process, review]

---

## Sources

The rules are original statements drawn from OWASP, the Python documentation, PEP 8, PEP 257, PEP 484, PyPA packaging guidance and the Twelve-Factor App ([links](https://github.com/Up-Coast/coast-engineering-standards/blob/main/rules/README.md#sources)).
