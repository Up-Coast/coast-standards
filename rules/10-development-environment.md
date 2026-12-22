# The development environment

*Last updated: 2026-12-22*

Read this when running commands, creating temporary files, cleaning up, switching branches, installing a device build or building Settings.

## Run atomic commands

Run one command at a time, with little piping. Never chain `cd X && …`: it never matches a saved permission. Keep the local settings allowlist current. [check: session:chained-cd]

## Never wait on a process by matching its name with `pgrep -f`

- **Do not write a loop such as `until ! pgrep -f "<name>"; do sleep 5; done`.** `pgrep -f` matches whole command lines, and the loop's own shell has that name in its command line. The loop finds itself and never ends. [check: review]
- Wait on a process you started by its process id (`wait <pid>`, or the tool's own completion notice). To wait on a process someone else started, take its id once (`pgrep -x <program>`, which matches the program name only) and poll that id with a time limit.

## Workspace housekeeping

- **Plan for disk use.** Check free space before large downloads, repeated builds, extra checkouts or new simulator and emulator images. Measure the task folder before and after heavy work. If space is tight, run one build at a time or pause before the next one. [check: process]
- **Isolate temporary files.** Use one private folder per run within the approved workspace or the tool’s temporary directory. Keep it out of version control. Use automatic cleanup on success, failure and cancellation where the tool supports it. [check: review]
- **Limit copies.** Reuse compatible build output where verification permits. When comparing clean builds, record each result and release its disposable output before the next build. Avoid a fresh permanent log, checkout or dependency installation for every attempt. [check: process]
- **Keep enough evidence to repeat the check.** Record the revision, command, result, failures and skips. Preserve required logs, test reports, manifests, patches and files needed to resume. Verify archives and their references before discarding originals. Keep secrets and personal data out of reports. [check: review]
- **Remove only your own disposable output.** Confirm the exact path, ownership and that no process or other task still needs it. Never follow a link outside the task folder or delete by age, name or ignored status alone. Leave uncertain files in place. [check: process]
- **Protect shared resources.** Routine cleanup excludes user files, unpublished work, other sessions, shared caches, simulator installations, databases and container volumes. Get explicit authorization for maintenance beyond the task. Follow `07-documentation-git-process.md` for worktrees and branches. [check: process]
- **Check before handoff or resuming interrupted work.** Recheck what remains and who needs it. Report significant retained paths, sizes, reasons and when they can be removed. Include measured space changes for large runs. Use the existing handoff. [check: review]

## Branch switching has a cost — plan for it

A branch switch invalidates build caches. Batch work per branch; a slow first build after a switch is not a regression. [check: process]

## A build installed straight onto a device works like one run from Xcode (apps)

- **A build installed straight onto a device from the builder's computer works exactly like one run from Xcode.** The builder can use all of it: nothing is paywalled or limited (the Developer menu's access starts on the owner's), sign-in works, and every token the server checks (App Check, App Attest) is accepted by the live server. Never install a build that depends on a debug token someone has to register. [check: process]
- **The server decides what an account may do. The app only shows it.** A developer or tester setting that changes what an account may do is sent to the server, and the server obeys it for the owner's account and ignores it from every other account. A setting only the app knows about is not allowed: the app lets the builder through and the server then refuses. [check: review]
- **The owner's own account is never blocked from testing, in any build.** One mark kept on the server says which account is the owner's, and the app and the server both read that one mark. That account is offered the Developer menu in every build, store test builds and store builds included. The menu's access choice covers the owner (everything, no limits), the free experience and each paid experience, so the owner can meet what any user meets. Setting the mark is part of setting the app up, and it is read back. [check: review]
- **Before saying a device build is ready, read the built app's settings back.** Every server address is whole, and the build number is the one just built. [check: process]
- **When the builder reports an error from a device build, read the server's log for that minute before reading code.** [check: process]

## Every app shows its version, and builder builds have a Developer menu (apps)

- **Settings shows the version and build number in every build, App Store builds included.** A person reporting a problem can then say which version they are on. [check: review]
- **Every app has a Developer menu in Settings, shown only on builder builds:** run from Xcode or installed straight from the builder's computer, never TestFlight or App Store builds. Decide it at run time from how the app was installed, not from the Debug configuration: device builds are often Release builds. [check: review]
- **The Developer menu holds:** run onboarding again; when the app uses RevenueCat, a switch between the app's RevenueCat plans (free, paid) that changes what the whole app shows; build details (commit, which server, server and App Check status); reset to a fresh install, behind a confirmation; and report a problem. An app with Beacon wires Beacon's Developer menu; it does not build its own. [check: review]
- **In an app with Beacon, shaking the device opens the problem report.** Reports from a builder build are marked as the builder's and are built straight away unless the report says to hold them. [check: review]

---

[← All rules](README.md) · [Documentation](../docs/README.md)
