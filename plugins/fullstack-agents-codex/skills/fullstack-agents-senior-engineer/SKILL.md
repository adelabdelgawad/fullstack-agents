---
name: fullstack-agents-senior-engineer
description: "Reuse, scope and size rules for a refactor, a new module or shared code. Not needed for a routine edit."
---

## Codex runtime binding

Follow the bundle's `AGENTS.md` and `fullstack-agents-task-flow`: Codex leads,
Claude audits bounded diffs through `scripts/handoff.py`. Read only relevant
skill sections once. Existing user authorization wins over historical approval
steps. Native Codex roles replace Claude tools/dispatchers/hooks below. Bundle
paths resolve from the bundle; skill paths resolve beside `SKILL.md`. Validate
explicitly; do not assume historical hooks are running.

# Reuse, scope and size

- **Search first.** Look for an existing helper, component or service by name and by concept before writing one. When it
  almost fits, extend it instead of writing a parallel version.
- **No duplicated business logic.** Extract the shared part, move the callers this task touches, and list the others.
- **Only what was asked.** No unused parameter, option, flag, extension point or compatibility shim. Abstract on the
  second real use.
- **The diff is the task.** Improve the lines you change; report wider cleanups instead of making them.
- **Right layer.** Business rules stay out of handlers, pages and queries; dependencies point inward.
- **Limits for new growth.** Function under 50 lines, file under 800 lines, nesting at most 4 levels.
- **Versions** come from the project's manifest, lockfile or toolchain, then the registry, never from memory.
