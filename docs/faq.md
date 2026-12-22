# FAQ

*Last updated: 2026-12-22*

**Will this slow down my commits?**

Commits scan the staged diff and check changed code. An unchanged pass may be reused. Type checking can load a whole project. Measure the actual time and select your [local verification setup](where-the-checks-run.md).

**Do I need GitHub Actions or a model account?**

No. Checks can run on your computer. The optional GitHub Actions template for web and other non-Apple projects uses your own runner. A new installation leaves the automatic fixer off.

**Does my code leave my machine?**

The local scanner reads files on disk. Git pushes send commits to your remote, and the wider runner can send run records to the configured Git branch. Release checks, repository protection queries, third-party tools and any model you choose may use the network. Review those settings for confidential projects.

**Will it rewrite my code?**

Checks report failures. The installer updates governed files. Automatic remediation can change code only when configured. Check `fixer.command` on existing installations.

**Will it replace my linter config?**

No. An existing linter config, or one you edit after install, is left alone.

**Will my existing git hooks stop working?**

No. They run after the standards' hooks, with the same arguments.

**My project has hundreds of warnings. Must I fix them first?**

No. They are recorded as a baseline with a deadline 90 days out. Until then, only new warnings refuse. After the deadline the count must be zero. See [How it works](how-it-works.md).

**Why does my first push pass when existing code breaks rules?**

Existing problems are recorded in the baseline instead of refused. Only lines you add from now on are judged.

**Can I turn off a rule I disagree with?**

Yes, a person can, in `.coast-eng-standards/config.json`. You can also set aside one rule on one file, or one pre-push check until a date, in `.coast-eng-standards/rules-exceptions.json`. AI agents cannot edit either file. See [Options](options.md).

**What does "rules enforced by a check: 24 of 74" mean?**

In this example, 24 rules name only enabled machine checks. The remaining rules include partial checks, advice, reviews and process requirements. See [How it works](how-it-works.md) for what the number measures.

**Why can't I use `--no-verify` when I'm in a hurry?**

It turns off every check at once and records nothing. A dated exception does the same job for one check, with a name, a reason and an end date.

**Does it work on Windows?**

Not yet. macOS and Linux only.

**Which languages and platforms are supported?**

Languages: Swift, Kotlin, Java, TypeScript, JavaScript, Python. Platforms: iOS, macOS, Android, React Native, web, Python services.

**Which version do I have, and how do I upgrade?**

Your installed release is in `.coast-eng-standards/standards-version`. Claude Code checks for same-major updates at startup when `auto_update` is on. A checkout with local changes or a detached HEAD waits ([Automatic updates](options.md#automatic-updates)). To upgrade by hand, run the installer with `--release latest`, or with a version number. It keeps your edits and updates the file. See [Quickstart](quickstart.md#updating-later).

**Where do I report a wrong check?**

Open an issue on the standards repository. Include the FAIL line and the code it refused.

**Where do the checks run, what do they cost, and why didn't tonight's deploy happen?**

See the FAQ in [Where the checks run](where-the-checks-run.md#faq): slow pushes, hooks that did not load, a red default branch, deploys, and Xcode Cloud hours or GitHub minutes.
