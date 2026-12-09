# The development environment

Read this when running commands, freeing disk, switching branches, installing a build on a device, or building Settings in an app.

## Run atomic commands

Run one command at a time, with little piping. Never chain `cd X && …`: it never matches a saved permission. Keep the local settings allowlist current. [check: session:chained-cd]

## Never wait on a process by matching its name with `pgrep -f`

- **Do not write a loop such as `until ! pgrep -f "<name>"; do sleep 5; done`.** `pgrep -f` matches whole command lines, and the loop's own shell has that name in its command line. The loop finds itself and never ends. [check: review]
- Wait on a process you started by its process id (`wait <pid>`, or the tool's own completion notice). To wait on a process someone else started, take its id once (`pgrep -x <program>`, which matches the program name only) and poll that id with a time limit.

## Disk space is a real constraint, and it breaks the tools

- **Check free space before booting an unfamiliar simulator runtime or emulator image.** [check: process]
- Cleanup order: old simulator runtimes (keep the project's), unused and unavailable simulator devices, build caches, scratch directories of ended sessions only.
- **Never delete a person's own files to reclaim space.** Report what is large. [check: process]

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
