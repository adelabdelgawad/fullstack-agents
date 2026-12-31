---
name: fullstack-agents-websocket
description: "Python (FastAPI/Starlette) WebSocket servers — connection management, rooms and message protocols."
---

## Codex runtime binding

Follow the bundle's `AGENTS.md` and `fullstack-agents-task-flow`: Codex leads,
Claude audits bounded diffs through `scripts/handoff.py`. Read only relevant
skill sections once. Existing user authorization wins over historical approval
steps. Native Codex roles replace Claude tools/dispatchers/hooks below. Bundle
paths resolve from the bundle; skill paths resolve beside `SKILL.md`. Validate
explicitly; do not assume historical hooks are running.

# Python WebSocket

Keep lifetime explicit: connect → accept → receive loop → disconnect → cleanup.
Reuse connection manager, rooms and protocol; validate messages and clean up on
disconnect/error. This skill owns the Python server; browser
lifecycle belongs to `skills/fullstack-agents-nextjs/references/live-updates.md`.

## Detailed guide

[references/skill-guide.md](references/skill-guide.md), on demand: open a section only when you need its detail.
Paths in it resolve beside this `SKILL.md`.

- Line 5: When to Use This Skill
- Line 14: Core Mental Model
- Line 29: Architecture Overview
- Line 54: File Structure
- Line 67: Core Principles
- Line 135: Extended Concepts
- Line 178: Generation Order
- Line 189: Quick Reference
- Line 210: What "Production-Grade" Means
- Line 223: Explicit Non-Goals
- Line 231: References
