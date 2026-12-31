---
name: fullstack-agents-constitution
description: "Create, update or check a project constitution — the versioned principles file (layers, language lanes, wire contract, quality limits) that gates check against."
---

## Codex runtime binding

Follow the bundle's `AGENTS.md` and `fullstack-agents-task-flow`: Codex leads,
Claude audits bounded diffs through `scripts/handoff.py`. Read only relevant
skill sections once. Existing user authorization wins over historical approval
steps. Native Codex roles replace Claude tools/dispatchers/hooks below. Bundle
paths resolve from the bundle; skill paths resolve beside `SKILL.md`. Validate
explicitly; do not assume historical hooks are running.

# Project constitution

The short, versioned file of principles a project sets for new code. Look for it in this order, and create it in the
first place that fits: `.specify/memory/constitution.md` (when `.specify/` exists), `constitution.md` or
`CONSTITUTION.md` in the root, `.claude/constitution.md`.

- Write it with the user; keep only sections that apply and stay under about 100 lines.
- Every change bumps the version and adds a one-line reason to History.
- When code and constitution disagree, fix the code or amend the constitution with the user. Never rewrite old code
  unasked.

```markdown
# [PROJECT] Constitution
Version: 1.0.0 — Amended: [DATE]

## Architecture
- [layers and dependency direction; services and their languages; who owns transactions]
## Wire contract
- [casing, pagination, list envelope; the source of truth; how a breaking change ships]
## Quality
- [warnings, secrets, configuration, the project's own test expectations]
## Non-negotiables
- [project rules, e.g. bilingual name_en/name_ar, soft delete only, no internal error detail on the wire]
## History
- 1.0.0 ([DATE]): initial constitution.
```
