# Keep module APIs compatible

*Last updated: 2026-12-22*

A module can keep the same name, imports and types while starting to return another account’s records. The import checker enforces the dependency boundary. Consumer tests and the reviewer establish what the caller can rely on.

## Review the design before copying it

Suppose completing a request removes a reminder. If the list only displays open requests, reading their current state may be enough. If people can snooze reminders and other services rely on them while nobody has the list open, a saved reminder may have its own lifecycle.

Trace the decision through every writer, including automatic ones. Try the simpler path against the agreed outcomes. If a required effect must survive a crash, test an interruption after commit, a retry and duplicate delivery. If the worker remains, check who consumes its output with the screen removed. If the whole capability is optional, check what stops producing work and how outstanding items are handled. Keep delivery safeguards wherever the outcome depends on them.

Include the decision and the evidence in the existing review. For a large restructure, revisit earlier work against the same starting revision. Distinguish a verified simplification from a dependency that moved elsewhere. See [Architecture and code](../rules/02-architecture-and-code.md).

## Decide what callers rely on

Before changing a used interface, identify its real callers, including routes, background jobs, other repositories and older clients. Record the current agreement in a consumer test or existing contract. Link it from the plan or ticket. Reuse existing tests and select the rows that apply.

| Area | What to preserve and prove |
|---|---|
| Inputs and outputs | Required and optional fields, defaults, nulls, units, enum values, ordering, pagination and limits. Compile an existing caller against the candidate. Check serialized fields at runtime. |
| Access and privacy | Signed out, insufficient privilege, right role in another tenant, revoked access and an authorized success. Check redaction, cache isolation and whether existence is intentionally hidden. Exercise database policies through a real restricted session where they matter. |
| Errors | The agreed status and stable error code, retryability and whether any data is disclosed. A product may intentionally hide a resource with 404. Avoid freezing incidental prose. |
| Effects | Persisted state, audit requirements, events, notifications, ordering, transaction rollback and absence of unauthorized effects. Failure auditing may itself be required. |
| Retries and old data | Idempotency, duplicate delivery, timeout after commit, concurrent requests, older payloads and readers during migration. Replay a representative prior message or record. |
| Optional providers | Missing module, registration or capability. Prove the documented fallback, especially denial when an authorization provider is unavailable. |

Use a representative caller at the public boundary. For example, check that the wrong account gets the agreed error and leaves the record and event queue unchanged. Pair it with a success so that denying every request also fails. Avoid asserting a private helper call. Test a repeated request when the operation must be idempotent.

## Select the right work

- For an internal change, run focused provider tests and the existing consumer examples for the affected behaviour. A private change can still alter a public outcome.
- For a public change, compile affected callers and run their contract tests. Include affected downstream flows, data readers and workers. A type check cannot see a changed permission or duplicate email.
- For shared policy, migrations or incomplete dependency information, widen the selection. A filename match or unchanged barrel file cannot establish the complete set. Use the full relevant suite when the affected set is uncertain.
- Run cheap checks locally. The independent runner can run the focused compatibility check before integration or before releasing a merged candidate. A deployment gate alone permits broken code on the default branch.

## Protect the reference outside the implementation

1. Choose an approved base commit. Freeze the requirement and the expected consumer examples before implementation. A small committed plan, an existing issue with an approved revision or an independently held test suite can provide this reference. The implementation author cannot approve a changed expectation.
2. The runner gets the base ID, proposed commit ID, protected paths and verifier command from a trusted source. Pin the standards copy and the verifier outside the writable candidate. Include the fixtures, snapshots, policy inputs and test-selection configuration the examples rely on. If a project has no contract examples yet, first establish a passing reference on the approved behaviour.
3. Run in an isolated, clean candidate checkout with a trusted toolchain. Install dependencies from reviewed inputs. Do not expose deployment credentials, privileged host sockets or production data to candidate code. Use a separate trusted step to decide whether to release the exact verified artifact.
4. Require the verifier to compile or exercise the previous consumer against the candidate. It must return a failure on missing, skipped or unsuccessful expected cases. Check each expected case in the results. Do not use a candidate-provided test-selection script or allow an empty run to pass.
5. Store the two commit IDs, selected tests, result, logs and independent verdict outside the change. Rerun on a new candidate. A plan or passing report written solely by the implementation agent cannot be the release decision.

Local Git hooks provide feedback. A person or agent with control of a checkout can change those hooks. For a binding decision, an independent runner or reviewer must control integration or deployment. This works with Claude Code, Codex and other editors. The installer ships the comparison tool. It cannot choose your trusted baseline, contract cases or release authority.

## Run the guard

Use a trusted copy of `enforcement/checks/contract_guard.py` from the standards release. The installer also ships it in the checks folder. Run from the candidate project root. Supply full commit IDs available locally and literal paths relative to that root. Set `STANDARDS` and `VERIFIER` to absolute paths on the runner. The verifier is an executable maintained outside the candidate.

```sh
python3 "$STANDARDS/enforcement/checks/contract_guard.py" \
  "$APPROVED_BASE" "$CANDIDATE" tests/contracts tests/contract-fixtures \
  --verify "$VERIFIER"
```

The guard compares Git objects including file modes. A changed, added, removed or renamed file under a protected directory requires review. Protect individual files when new cases should be added alongside them. A missing baseline path, a symbolic link in the reference, a dirty checkout or checking out the wrong candidate prevents a successful verification. The verifier runs only after the comparison passes. Keep its temporary outputs outside the checkout.

Exit 0 means the selected mode succeeded. Exit 1 indicates a changed reference or failed verifier. Exit 2 indicates invalid input or an unavailable check. A release decision requires both exit 0 and `"verification": "passed"`. The optional `--evidence-only` mode replaces `--verify` for a quick comparison. It never runs tests and reports `"not-run"`. The guard trusts the verifier’s exit status and cannot certify the quality of its assertions.

## Limit a task to approved paths

When an assignment limits which files may change, give the trusted runner the approved paths before work starts. Keep them with the original instructions outside the implementation agent's control. For example, allow edits to the import code and its tests while protecting the existing contract suite.

```sh
python3 "$STANDARDS/enforcement/checks/contract_guard.py" \
  "$APPROVED_BASE" "$CANDIDATE" tests/contracts \
  --allow-change src/import --allow-change tests/import \
  --verify "$VERIFIER"
```

Repeat `--allow-change` for each literal path relative to the repository root. An existing file covers that file alone. A folder or new path covers the named path and its descendants. Use no trailing slash or wildcards. The guard checks both ends of a move and rejects new or changed symlinks and submodules. Protected evidence takes precedence even inside a permitted folder.

A violation returns exit 1 before the verifier runs. Inspect `out_of_scope` for path violations and `changed` for changes to protected evidence. Omitting the flag leaves the original evidence check in place. The option checks committed differences only. It cannot prevent local edits, detect external actions or decide whether an allowed file now does the wrong thing. Review the behaviour independently against the original request.

## Try a TypeScript consumer

The [web example](https://github.com/Up-Coast/coast-engineering-standards/tree/main/enforcement/examples/web-contract) contains an in-memory approval module, a consumer with independently declared types and a verifier. It exercises signed-out, wrong-role and wrong-account calls, error fields, successful writes and retries. The specific error numbers belong to the example. Real projects choose their own disclosure policy.

Copy `src/` and `contracts/` from the example to a new disposable Git repository and commit them. Record that commit as `APPROVED_BASE`. Make a change and commit it as `CANDIDATE`. Put a trusted TypeScript compiler and Node on the runner’s PATH. From the example project run the following with the original release outside that checkout.

```sh
python3 "$STANDARDS/enforcement/checks/contract_guard.py" \
  "$APPROVED_BASE" "$CANDIDATE" contracts \
  --verify "$(command -v python3)" -I "$STANDARDS/enforcement/examples/web-contract/verify.py"
```

Try changing the role check, returning an extra private field or emitting a second event on retry. Those changes should fail the consumer. Change its expected response as well and the guard should refuse the change to the evidence.

## When the contract needs to change

A security correction can require withdrawing an unsafe behaviour immediately. Document the intended revocation and prove the denied case. Never keep an unsafe grant to satisfy an old test. For other breaking changes, identify affected versions and choose a coordinated migration or a versioned transition. Include stored events, older clients and rollback. Remove the old path when its consumers have migrated.

Review the original and proposed expectations together. Record why the old assertion is obsolete, the replacement evidence, affected callers and the owner’s decision for that exact change. The independent runner can use a separately approved reference for the intended change. Keep unaffected obligations protected. Never automatically advance the reference to a failing candidate.
