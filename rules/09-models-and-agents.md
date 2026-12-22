# Working with models and agents in a codebase

*Last updated: 2026-12-22*

Read this when a task picks a model or effort level, or needs a change in code it does not own.

## Model effort is set deliberately, and frugally

- **Respect the builder’s model and effort settings.** Where the choice is delegated and the tool supports it, use the lowest effort that reliably meets the task’s quality requirements. [check: process]
- **Set it per role, not globally.** Reviews and second opinions lean higher; classification, extraction and yes/no checks run at minimum. [check: process]
- **Tune from recorded real spend, never from paid calibration runs.** [check: process]

## Know which model is running before you start

- **Check the model only when the builder explicitly requires one.** Report a mismatch or an identity you cannot verify before starting the affected task. Routine tasks need no model announcement. [check: process]

## Don't dictate diffs into code you don't own

Send the builder of that code (agent, team or maintainer) the task and the goal, never the diff, and let it decide how. [check: process]

## Check what you already have before adding manual steps

Before asking a person to do something by hand, check skills, the tooling reference, memory and connected servers. If a block prevents automation, say so and how to fix it; never invent a manual workaround. [check: process]

---

[← All rules](README.md) · [Documentation](../docs/README.md)
