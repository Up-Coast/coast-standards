# Documentation, git, and process

*Last updated: 2026-12-21*

Read this when a task commits, pushes, reviews or writes docs.

## Git

- **Commit per task, not per session.** Each is one finished, tested task, named in its message. [check: process]
- **Every session's work ends merged into the default branch and pushed there, in the same session — no exceptions.** Pushing a work branch is a backup, not done. Work may wait off the default branch only while an integration session is running that will merge it. A branch is never left as the only copy of finished work. If refused, fetch, reconcile, retry. [check: session:unpushed-at-stop]
- **Repos are private in the builder's organization** unless the builder says otherwise. Secret-scan all history before a first push: server keys, `.p8`/`.p12` and `.env` files block it and are reported; client-safe SDK keys do not. [check: process, scan:secret-literal]
- **Worktrees: fine when a person or session manages them; not in shipped software.** The creator cleans them up. Shipped software uses one checkout unless cleanup survives every ending (pause, block, crash, abandon). Park work as a commit on its branch; keep `main` releasable. [check: process]
- **Each background agent works in its own worktree on its own branch, commits locally and never pushes, deploys or migrates.** The builder may ask for the branches to stay local until the work is done. [check: process]
- **One integrator ships.** Background builders commit locally. The integrator combines the work and follows the project’s configured gate on the integrated revision. Use the verification cadence in `06-testing.md`. A merge gives no new authority to deploy or migrate. [check: process]

- **A server deploy that device testing needs goes out at once.** When new work cannot be tried on the builder's own device until the server has it, and the product is not live and has no test server, the session runs the project's listed test deploy command (`deploy.test_commands`) straight from its work. It does not wait for the push checks or the whole set, and does not wait to be asked. It merges to the default branch as usual afterwards, and says in one line what it deployed. Only the listed commands go out this way; every other deploy still needs the builder's ask. The whole set runs in the nightly run or before a release build. The owner lists the commands and empties the list once the product is live or a test server exists. [check: session:deploy-needs-ask]
- **A ticket is closed in the same turn its work reaches main.** Merged means done: comment with the commit and close the ticket then, and say in that comment what is still unproven. Never leave it open to wait for the builder's testing; a problem found later is a new ticket, or a reopened one only when the work was wholly wrong. Before ending a turn that merged work, check that every ticket it was for is closed: no later session knows to do it. [check: process]
- **A session that installs a new release of the standards applies its new and changed rules to the existing code, sized in story points first.** A 3 or less (one module or feature, a handful of files, a mechanical change, the existing tests show nothing broke) is fixed in that session, in its own commit, before other work. A 5 or more (many files, more than one module or feature, real unknowns, or regression testing beyond the existing tests) waits for the builder's yes, asked in one line with the size and the reason. A session whose remote already carries the release merges it instead and fixes nothing twice. [check: process]
- **Remove a worktree and delete its branch as soon as its work is on the default branch.** Delete the branch locally and on the remote at once; a branch whose work is on the default branch has no reason to exist, and a branch is never kept as the only copy of finished work. Idle worktrees cost disk and memory on a shared machine. [check: process]
- **Protect the default branch where the platform allows it.** Require a pull request. Prevent deletion and force-pushes. Keep the bypass list empty. [check: tool:gh-ruleset]
- **Versions and build numbers.** One file holds the version, raised only per release with a dated change-log section. Builds get an increasing number from one source and record their commit. Git-installed repos raise and tag the version every merge to main. The build number is a separate counter that rises on every upload; it is never part of the version and never the patch number. [check: review]
- **Decide the version from what changed since the last release, by the project's scheme (`versioning.scheme` in the config), before cutting any build or release.** A new build of the same work raises only the build number. Work that users can see or use raises the version, even when the build number also rises: shipping changed features under an unchanged version is a defect. A product that has not launched publicly is never 1.0 or higher. The default scheme is `semver`: 0.x (0.1, 0.2, 0.3) for beta releases to testers, the MVP phase; 1.0 for the first public launch; a minor version (1.0 to 1.1) for new functionality in existing features or a new smaller feature, including fast-follow releases after launch; a patch version (1.1.1) for bug fixes and very small changes users probably will not notice, and nothing else; a major version (1 to 2) for something significant: a major new feature area, a complete redesign or rebrand, or a fundamental change in how the product works. Other schemes exist, such as dates or week numbers (1.26.2 for major 1, week 2 of 2026); what matters is being consistent. A project on one sets `versioning.scheme` to `calver` (the version is built from the release date, in the form `versioning.custom` describes when it is not blank) or `custom` (the builder describes the scheme in `versioning.custom`, and the agent follows that text instead of the default). [check: review]

## Verification at commit, push and release

- **Use the installed hooks.** The commit checks staged work. The default-branch push runs the checks selected by the project configuration and the changed paths. A work-branch push alone provides no proof. Never bypass the hooks. [check: session:no-verify]
- **Check the integrated revision.** Hosted CI is optional. When the project defers wider checks, identify the runner or nightly process that actually runs them. Verify a passing result for the release revision before publishing. A merge alone cannot establish release readiness. [check: process]

- **One implementation of each check, run in both places.** The hook calls the script CI runs; never write a local "mirror". [check: process]
- **Know what a hosted run costs before scheduling one.** Use the smallest runner, prefer Linux to macOS, cancel superseded runs, skip changes that cannot break the build. Install shipped workflows only on request. [check: process]

## Pull requests

- Commit the task text with the change, in a predictably named file.
- Self-check before review: rules followed, no inline UI strings or styles, architecture approvals honoured, each test states its criterion.
- Attach screenshots of designed features. Flag sensitive code for heavier review.
- A rejection names the problem and a compliant version. A review lists each check, pass or fail, citing real files and rules.
- Propose uncovered work as a task; never build it silently. When a finding contradicts the spec, the spec wins; flag it.
- Work that skipped review or testing is unfinished. [check: process]

## Documentation

- **Update the sources of the project reference.** Keep module overviews and function documentation beside the code. Refresh the local reference with `project_docs.py --write` from the installed checks folder. Inspect `--check` and reconcile gaps with the public entries. A generated list alone cannot attest to behaviour. [check: process, review]
- **Verify both audiences.** For developer documentation, run the example against the current revision and check the public contract. For a user guide, walk the actual task with the intended role, check the visible result and a recovery path, and omit confidential details. [check: review]

- **Docs ship WITH the feature, not after.** When a behaviour, command, flag, setting, file location or message changes, update every doc describing it in the same change: README, guides, references, troubleshooting, diagrams, change log. [check: process, review]
- **Documents follow the project's writing instructions.** Use `write-developer-documentation` and `write-a-guide` in `.claude/skills/`, unless the project replaced them. [check: review]
- **Prefer diagrams over prose sprawl.** Diagram every significant new class or module. Update diagrams in place; fix your own unasked and say so. [check: process]
- **One predictably-named document per subject.** Create only defined types. Edit the subject's document, found by name; never make one-offs, delete or recreate. Never tie tooling to Markdown. [check: process]
- **Decision log:** decision, reason, date, scope; global (few, always loaded) and feature-level. Log only trade-offs that would be re-argued. [check: process]
- **Change log:** written for stakeholders, as the source of release notes. [check: process]
- **Plain-language product explanation grows as you build**: a "how it works" doc and candidate FAQ entries. [check: process]

## Pending-work hygiene

Each item is in exactly one list:

1. **Remaining work**: committed and in order.
2. **Deferred ideas**: may be built later.
3. **Out of scope**: decided against. Never re-raise without a person's explicit approval.

File a deferral or rejection in the deciding session. People's tasks go in the project's one tracker entry, with agent and builder lists. Never use a second tracker. [check: process]

## Commit and PR cadence for agent-built work

- **Commit at every step boundary**: plan agreed, generated files, tests, implementation. [check: process]
- **Two PRs per feature: the plan merges before the implementation opens.** [check: process]
- **External working-tree drift gets its own commit.** Describe it factually; mention it once. **Never restore deleted files automatically.** [check: process]
- **Never run git against a network or FUSE-mounted working copy**, such as a sandbox mount. Use a local clone; back up by pull, merge, push. [check: process]

## Reviews are real reviews

- Check the repository's actual merge requirements. A pull request can require zero GitHub approvals. Required approvals, resolved conversations and hosted status checks depend on repository settings. A project can run its checks locally and record an independent review outside GitHub.
- The reviewer decides what blocks. Record the verdict and evidence in the project's review record. When using pull request comments, resolve each thread there. Only the reviewer can clear a blocker after the fix.
- **Everything a verdict cites is mechanically verified to exist.** Code checks each cited file, component and rule id. Logged outcomes expose unreliable reviewers. [check: process]
- With one provider, a two-provider review uses another model of that family and records the shared bias.

## Documentation is generated, not written, where it describes code

- **The API reference is generated from the code**: public types and functions with signature, doc comment and parameters, plus class diagrams, regenerated each check run. [check: process]
- **Generated docs are a review input.** One that reads wrong is a code smell to file. [check: process]
- **Four documents every codebase keeps**: a **module map** (each module's job and allowed dependencies; read before planning), a **glossary and naming conventions** file, a **docs manifest** (each doc and when to read it), a **feature-flag registry** (state, owner, expiry). [check: process]

---

[← All rules](README.md) · [Documentation](../docs/README.md)
