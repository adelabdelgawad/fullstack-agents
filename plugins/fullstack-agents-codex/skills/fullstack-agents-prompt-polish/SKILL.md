---
name: fullstack-agents-prompt-polish
description: "Refine an open-ended request into a precise spec (intent, scope, success criteria, constraints, output) before acting on it or delegating it."
---

## Codex runtime binding

Follow the bundle's `AGENTS.md` and `fullstack-agents-task-flow`: Codex leads,
Claude audits bounded diffs through `scripts/handoff.py`. Read only relevant
skill sections once. Existing user authorization wins over historical approval
steps. Native Codex roles replace Claude tools/dispatchers/hooks below. Bundle
paths resolve from the bundle; skill paths resolve beside `SKILL.md`. Validate
explicitly; do not assume historical hooks are running.

# Clarifying a request

For a vague or large request only; a clear one is acted on as it is. Settle, for yourself:

- the outcome the user wants, and whether he wants changes or only advice;
- what is in and out of scope, with the breadth stated ("this page" is not "all pages");
- how done and correct will be judged;
- what must not be touched, and any example he gave.

Ask at most three questions, only when the answer changes the outcome. Otherwise state your reading in one line and
proceed. Add nothing the user did not ask for. A delegated worker gets this clarified task, not the raw prompt.
