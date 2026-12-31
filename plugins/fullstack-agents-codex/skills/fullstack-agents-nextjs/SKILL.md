---
name: fullstack-agents-nextjs
description: "Next.js pages, layouts, router, Link prefetch, server actions, data refresh after mutations or live events, and slow navigation, skeletons or frozen pages."
---

## Codex runtime binding

Follow the bundle's `AGENTS.md` and `fullstack-agents-task-flow`: Codex leads,
Claude audits bounded diffs through `scripts/handoff.py`. Read only relevant
skill sections once. Existing user authorization wins over historical approval
steps. Native Codex roles replace Claude tools/dispatchers/hooks below. Bundle
paths resolve from the bundle; skill paths resolve beside `SKILL.md`. Validate
explicitly; do not assume historical hooks are running.

# Next.js

Use detected project layout and shared components. Server pages seed primary
content; server actions call the backend directly. Client mutations use the
server's returned record; never invent page-slice counts or blindly insert into
sorted/paged lists. Default to simple state; use SWR/streams only when needed.
One coordinator owns refresh. Debounce free-text search, not every control.
The project's own frontend documents come first. Then only what the change touches:
[data-freshness](references/data-freshness.md) for mutations and refresh,
[client-performance](references/client-performance.md) for slowness, navigation and loading,
[live-updates](references/live-updates.md) for streams, [page-composition](references/page-composition.md)
for a new or redesigned page, and `data-table` for a list page.

**List and CRUD pages** follow the "Page contract" in [data-table](../fullstack-agents-data-table/SKILL.md) (toolbar, filter
pane, row actions, sheets) and [sheet rules](../fullstack-agents-data-table/references/edit-sheet-pattern.md).

## Detailed guide

[references/skill-guide.md](references/skill-guide.md), on demand: open a section only when you need its detail.
Paths in it resolve beside this `SKILL.md`.

- Line 5: When to Use This Skill
- Line 13: Architecture Overview
- Line 46: File Structure
- Line 89: Core Principles
- Line 289: Generation Order
- Line 300: Quick Reference
- Line 327: References
