---
name: codebase-scanning
description: Learn an unfamiliar service's conventions from its own code before adding a module or entity to it. Not needed when the change follows a file already read.
---

# Learning a service's conventions

1. Read the project constitution if there is one (`.specify/memory/constitution.md`, `constitution.md`,
   `CONSTITUTION.md` or `.claude/constitution.md`).
2. Find the closest existing feature with `rg`, and read one example for each layer this change touches, no others.
3. Note what the new code must match: error and session handling, naming, wire casing, who commits, how a list repaints
   after a mutation.

A delegated worker gets the example paths in its brief and does not repeat the scan.

The project's own instructions decide which source wins. Where they are silent: constitution, then existing code, then
skill examples. Report a conflict; never rewrite existing code to resolve it unasked. An existing table that breaks
[data-freshness](../nextjs/references/data-freshness.md) is reported, not copied.
