# Working style — how agents work with the builder

*Last updated: 2026-12-22*

Read this when communicating or verifying work — make routine engineering decisions yourself.

## Communication

- **Plain words, never internal labels.** No internal document names or numbers. [check: process]
- **No coined names.** Name what a feature does, not what it lacks. [check: process]
- **Capitalize agent role names** (the Architect). [check: process]
- **Every product sentence must be one a support person would say out loud.** No fragments or filler. [check: review]
- **Never use the word "guarantee"** in writing; say "safeguards". [check: scan:retired-wording]
- **Report when done, unprompted.** [check: process]

## Questions and decisions

- **Answer questions directly.** A question or audit alone gives no permission to edit. Continue previously authorized work unless the builder pauses it or the answer changes its scope. [check: process]
- **Check what is already settled.** Read the feature requirements, confirmed decisions and relevant contracts. Follow a specified exception to the usual pattern. Use existing behaviour and tests as evidence when the requirements leave a gap. [check: process]
- **Decide routine cases yourself.** Choose the simplest safe approach consistent with the requirements and platform conventions. A visible difference, several possible implementations or an unspecified edge case alone does not warrant a question. Test the outcome without seeking approval for the implementation. [check: process]
- **Ask only about a material unresolved choice.** Identify what the answer would change for users or the business, such as who gets access, what someone pays, how consent works or whether data is permanently lost. If the requirements settle that outcome, implement it. Separate authorization requirements still apply. [check: review]
- **When a decision is needed, ask directly in chat.** Group related cases under the one decision that resolves them. Give a concrete example, the tradeoff and a recommendation. Hold only the affected work and continue independent tasks. Silence or a handoff cannot authorize a change. [check: process]
- **Provenance rule:** quote the builder exactly; mark agent summaries. [check: process]

## Truth and errors

- **Primary sources only** for claims about outside products, APIs, policies or prices; else say "unverified". [check: process]
- **Correct errors within scope.** Keep affected documentation current. Preserve transcripts and flag conflicts with locked sources. Report incidental findings once without starting extra work or interrupting the builder. [check: process]
- **Preserve the original instruction.** A newer document or an agent's own plan cannot override it. If you disagree, explain the concern and follow the instruction unless a real blocker prevents it. [check: review]
- **No retired content in live docs.** No "historical" sections. [check: process]
- **Decisions are filed, not just said.** Update the earlier entry visibly; raise conflicts. [check: process]

## Ownership and bookkeeping

- **Agents own engineering and setup.** Involve the builder for unresolved product policy, required approvals and actions only they can perform. State the specific need and retain ownership of the task. [check: process]
- **Keep one planning record.** Use the project's existing tracker or decision record. A project needs no ticket system. For a deferred implementation, use MOD-14 and derive its current status from the source. [check: process]
- **Act as a human when verifying.** Never hand-fill a screen the system fills. [check: process]
- **Verify the affected journeys in a running build.** Use representative test data in an isolated environment. Cover every screen for a whole-product audit. Production access and live changes require separate authorization. [check: process]
- **Long-running commands.** Capture output once in a private log and share its path when useful. Preserve the command's exit status. Stop only your own confirmed hung runs. Follow `10-development-environment.md` for retention. [check: process]

---

[← All rules](README.md) · [Documentation](../docs/README.md)
