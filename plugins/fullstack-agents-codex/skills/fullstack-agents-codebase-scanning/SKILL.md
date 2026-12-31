---
name: fullstack-agents-codebase-scanning
description: "Learn an unfamiliar service's conventions from its own code before adding a module or entity to it. Not needed when the change follows a file already read."
---

## Codex runtime binding

Follow the bundle's `AGENTS.md` and `fullstack-agents-task-flow`: Codex leads,
Claude audits bounded diffs through `scripts/handoff.py`. Read only relevant
skill sections once. Existing user authorization wins over historical approval
steps. Native Codex roles replace Claude tools/dispatchers/hooks below. Bundle
paths resolve from the bundle; skill paths resolve beside `SKILL.md`. Validate
explicitly; do not assume historical hooks are running.

# Learning a service's conventions

1. Read the project constitution if there is one (`.specify/memory/constitution.md`, `constitution.md`,
   `CONSTITUTION.md` or `.claude/constitution.md`).
2. Find the closest existing feature with `rg`, and read one example for each layer this change touches, no others.
3. Note what the new code must match: error and session handling, naming, wire casing, who commits, how a list repaints
   after a mutation.

A delegated worker gets the example paths in its brief and does not repeat the scan.

The project's own instructions decide which source wins. Where they are silent: constitution, then existing code, then
skill examples. Report a conflict; never rewrite existing code to resolve it unasked. An existing table that breaks
[data-freshness](../fullstack-agents-nextjs/references/data-freshness.md) is reported, not copied.
