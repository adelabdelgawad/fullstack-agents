---
name: fullstack-agents-debug
description: "Any bug, error, unexpected behavior, slow page, long loading skeleton or latency complaint — establish the root cause before any fix."
---

## Codex runtime binding

Follow the bundle's `AGENTS.md` and `fullstack-agents-task-flow`: Codex leads,
Claude audits bounded diffs through `scripts/handoff.py`. Read only relevant
skill sections once. Existing user authorization wins over historical approval
steps. Native Codex roles replace Claude tools/dispatchers/hooks below. Bundle
paths resolve from the bundle; skill paths resolve beside `SKILL.md`. Validate
explicitly; do not assume historical hooks are running.

# Debugging

**No fix before the cause is understood.**

1. **Reproduce** the failure, or collect direct evidence of it: exact output, input, service, time. Failing to reproduce
   is not a finding that nothing is wrong; report what you tried and what is missing.
2. **Investigate.** Trace the data from input to failure, read the whole stack trace and the retained logs, and check
   recent changes to the failing path. For latency measure server and browser time separately; for SQL run
   `EXPLAIN ANALYZE`. Continue until one sentence explains the whole reported symptom: who is affected, direction,
   timing and amount. A cause that explains part of it is one cause.
3. **Fix** the cause with the smallest change. An added catch, a suppression or a longer timeout is not a fix.
4. **Verify** with the original reproduction and the closest affected tests.

Return to step 2 when a fix moves the problem, when it works and you cannot say why, or after two failed repairs. Do not
rerun a failing or slow check without new evidence, and measure before raising a timeout.

A question or a report ends at step 2; change code only when a change was asked for.

## Escalated investigations

The symptom was reported before, affects real users or production, contradicts the metrics, persists after a fix, or
the user disputes an earlier conclusion: read [the escalated procedure](references/escalated-investigation.md) before
you conclude. Ordinary bugs do not need it.
