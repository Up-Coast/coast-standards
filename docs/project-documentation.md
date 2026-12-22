# Document a project

*Last updated: 2026-12-22*

Keep a description with every named function and a short guide with every module. The installer and successful full verification runs turn those sources into a searchable local reference. You can rebuild it in any editor, without an AI service.

## Read or rebuild the reference

Run these commands from the project root. The examples use the default installation path.

```sh
python3 .coast-eng-standards/checks/project_docs.py --write
python3 .coast-eng-standards/checks/project_docs.py --check
```

| Command | Result |
|---|---|
| `--deferred` | List current explicit deferrals and potential stubs. Combine with `--json` for data or `--check` for an audit. Use `--write` alone for the full local reference. |
| No flags | Print the current Markdown reference. |
| `--json` | Print the machine-readable inventory for a documentation tool. |
| `--write` | Refresh `reference.md` and `reference.json` in `coast-eng-standards-gate/` under this checkout’s Git directory. The command prints the location. |
| `--check` | Report missing module summaries, missing descriptions for recognized functions and inventory problems. Exit 1 if gaps remain, 0 for a clean report and 2 on a command error. Combine with `--json` or `--write` as needed. |

The generator reads tracked and non-ignored new files in the working tree. It skips common test files, installed checks, lint and test configuration, and dependency and build folders. It uses the same module lookup as the import checker. Each entry includes the module, source path, declaration name, kind, line number and available documentation. Web and React Native modules also list the public entry files identified by the import checker. A symbol appearing in this internal reference conveys no permission to import it.

Installation and a successful full battery refresh the local files. A dry run, normal edit, commit, quick push or reuse of an earlier result does not. Run `--write` after editing the sources. Run `--check` in the project’s independent check if you want missing documentation to block a release. The existing public declaration check remains active according to your settings.

The generated files stay local. Worktrees have separate copies. Never publish them automatically. They include internal names and comments. Review the intended audience, remove confidential details and regenerate from the approved release before sharing.

## Identify deferred work

An operation can remain callable while the builder postpones an optional effect. Keep the actual decision in the existing workflow. A ticket system is optional. The live inventory comes from the implementation.

1. Check the approved scope. If an idea has no callers, omit the placeholder. If the missing effect is required, hold the dependent claim or operation. Never skip access control, consent, a charge or a required write.
2. Document only the missing operation with `@deferred missing effect | caller behaviour`. Keep its body to a single explicit return. Give partial work a separate function so real effects stay visible.
3. Return a distinct case in the existing outcome convention. Use a compatible internal boundary when callers rely on an existing public API. Handle the result explicitly. A feature flag alone only describes availability.
4. Exercise the real caller. Verify the retained outcome, the missing effect and the absence of misleading receipts or success events. Test actual failures separately. Report the distinction to the owner.
5. When implementing the effect, remove the marker and placeholder result together. Keep the other caller guarantees. Verify the actual effect and regenerate the reference. Close any related ticket.

For example, a meditation app can save the script now while its owner decides how to store individual audio blocks. The caller keeps both outcomes. It can never infer audio storage from script creation alone.

```swift
enum BlockStorage {
    case notImplementedYet
}

/// @deferred Audio blocks are not stored | Keep the script and omit the audio receipt
func saveAudioBlocks(_ blocks: [AudioBlock]) -> BlockStorage {
    return .notImplementedYet
}

func createMeditation(_ draft: Draft) throws -> Creation {
    let script = try saveScript(draft.script)
    let audio = saveAudioBlocks(draft.blocks)
    return Creation(script: script, audio: audio)
}
```

Use the language's normal documentation syntax. Put the marker on its own documentation line immediately above the function. For Python, put it in the function docstring. Choose a typed case when supported. The identifiers below belong to the application. The standards add no runtime library.

| Platform | Documentation | Example explicit return |
|---|---|---|
| iOS, macOS | `/// @deferred …` | `return .notImplementedYet` |
| Android | `/** @deferred … */` | `return Storage.NotImplementedYet` in Kotlin, `return Storage.NOT_IMPLEMENTED_YET;` in Java |
| Web, React Native | `/** @deferred … */` | `return Storage.NotImplementedYet;` using an enum or named constant |
| Python | `"""@deferred …"""` | `return Storage.NOT_IMPLEMENTED_YET` |

Use `@no-op reason` only for a genuinely complete, deliberately empty contract. For example, a silent progress observer accepts progress updates and intentionally displays nothing. A future writer that currently discards data cannot use that exemption.

### Audit an existing project

Run this command from the project root. Use your configured checks directory if it differs.

```sh
python3 .coast-eng-standards/checks/project_docs.py --deferred --check
```

The report labels each recognized function with its current file and line. A `deferred` row describes the missing effect and the permitted fallback. A `review` row means the scanner found a possible stub or a mismatched marker. The combined command returns 1 for review items or source inventory errors. It allows documented deferrals. It does not enforce documentation coverage. Run `--check` separately for that. Omit `--check` to inspect without gating. Run again after changes. A stored report only describes its generation time.

The normal change check examines affected named functions, including deletion of an implementation. The audit also covers older code. Review empty bodies, common placeholder forms and stale markers before adopting changes. An upgrade alone gives no authority to implement, delete or mark a capability as deferred.

The reader uses Python syntax trees and conservative patterns for common named functions and methods in other languages. It skips interface-only declarations, test doubles in recognized test paths and anonymous callbacks. Complex syntax, generated code, feature flags, indirect calls, partial implementations and plausible success values can hide gaps. Check required effects through their consumers and persisted state. No scan establishes that the builder approved a deferral.

## Document a module once

Use `MODULE.md` in the module root or an existing module `README.md`. Start with a title and a short paragraph explaining what this module does and for whom. The reference takes its summary from the first prose paragraph. Keep these sections as short as the module permits.

| Section | What a maintainer needs |
|---|---|
| Purpose | The outcome, owner and responsibility that belongs elsewhere. |
| Public operations | Caller, supported entry point and one working example. Link to the source for exact signatures. |
| Rules | Required role, tenant or resource scope, information withheld and known failure outcomes. |
| Effects | Writes, transactions, events, ordering, retries and recovery. Include behaviour when an optional dependency is absent. |
| User journey | Starting screen, prerequisite, action, visible result and a recoverable failure. Link the relevant guide and tests. |
| Verification | A repeatable test command and the contract examples that demonstrate the result. |

For a module without a user interface, describe the caller’s observable result. Omit irrelevant sections. A small utility can fit in a paragraph and an example.

## Document functions where they live

Use Swift `///` or documentation blocks, Kotlin KDoc, Java Javadoc, JavaScript or TypeScript JSDoc, and Python docstrings. Place the comment directly above the declaration, or as the first statement inside a Python definition. Include private helpers and named methods. A helper can take one sentence that explains a non-obvious decision.

Document the result, input constraints, units, important defaults and error cases. For a public operation, state who may call it and what changes on success, failure and retry. Keep the details true to the implementation and [consumer contract](module-contracts.md). Avoid credentials, customer records and copied source code.

```ts
/**
 * Reserve a place for the signed-in learner.
 * @param courseId Course in the learner's organization.
 * @returns The existing reservation when the request is repeated.
 * @throws EnrollmentClosed when no new places are available.
 */
export async function reservePlace(courseId: string) {
  return reservations.reserveOnce(courseId);
}
```

A reference generator cannot discover a promise such as “retrying is safe” from this signature. The author documents that promise and the reviewer checks a repeated request against observed state.

## Produce two different documents

**For a developer**, begin with the module guide and the generated reference. Follow the entry point into the implementation. Run the example. Check callers, error handling, permissions and persistence against independent tests. Link the source and state the release the example used.

**For a person using the product**, start from a task and actually perform it with the intended permissions. Use visible labels in the right language. Describe what changes, how to recognize success, and how to recover from a refusal. Verify screenshots against the release and remove account details. Leave function names and internal error codes out unless the reader needs them to solve a problem.

For example, if a learner can reserve a place, demonstrate it on the course page. Verify the confirmation, reopen the page and confirm there is still one booking. Try a closed course and document the actual next step shown. A guide must never promise a waitlist just because the implementation has a queue.

## Check the limits

The scanner recognizes common declarations across the supported languages. It can miss generated APIs, dynamic assignments, anonymous callbacks, unusual syntax, re-exports and some nested or multiline declarations. Match the report against each module’s public entries and native tools. The reference does not judge whether an explanation is accurate. An empty or incomplete inventory needs investigation.
