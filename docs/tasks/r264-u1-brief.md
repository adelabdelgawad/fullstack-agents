TASK: docs/tasks/r264-relayed-approval.md#T2
GOAL: The user's answer relayed by the CTO resolves exactly one named user blocker in the worker session, only when delivered into the worker's herdr pane, its verbatim words equal the CTO log entry and the delivery names that session and blocker. A peer SendMessage never counts.
PLAN: none: lead plan in docs/tasks/r264-plan.md (sites 1-6 and Tests; read it whole, it is the spec)
ALLOWED_PATHS:
plugins/fullstack-agents/scripts/lib/cto_route.py
plugins/fullstack-agents/scripts/lib/cto_delivery.py
plugins/fullstack-agents/scripts/lib/request_inbox.py
plugins/fullstack-agents/scripts/lib/task_blockers.py
plugins/fullstack-agents/scripts/lib/prompt_history.py
tests/dashboard/test_cto_route.py
tests/dashboard/test_request_inbox.py
tests/dashboard/test_task_blockers.py
plugins/fullstack-agents/agents/lead/cto.md
plugins/fullstack-agents/agents/lead/fullstack-agent.md
plugins/fullstack-agents/skills/team-coordination/SKILL.md
plugins/fullstack-agents/skills/task-flow/references/task-tracking.md
docs/CTO_ROUTER_DESIGN.md

AUTHORITATIVE: docs/CTO_ROUTER_DESIGN.md §4.4 (update it); AGENTS.md.
KNOWN-RED: none known.
PATTERN: herdr fakes tests/dashboard/test_cto_route.py:33 `fake_herdr` and :94; inbox capture tests in tests/dashboard/test_request_inbox.py; user-blocker resolve tests/dashboard/test_task_blockers.py:133-152.
ACCEPTANCE:
1. Every test listed under "Tests" in the plan exists and passes; each fails before the change.
2. `python3 -m py_compile` of the five lib files exits 0.
3. Text: cto.md, fullstack-agent.md, team-coordination SKILL.md and task-tracking.md state the rule in one or two sentences each (peer SendMessage still never counts; only a verified pane relay bound to the blocker, resolved with `fsa-task resolve --id B<n> --request R<m>`); no other wording changes.
BUILD: python3 -m py_compile plugins/fullstack-agents/scripts/lib/cto_route.py plugins/fullstack-agents/scripts/lib/cto_delivery.py plugins/fullstack-agents/scripts/lib/request_inbox.py plugins/fullstack-agents/scripts/lib/task_blockers.py plugins/fullstack-agents/scripts/lib/prompt_history.py
FORBIDDEN: editing plugins/fullstack-agents-codex/, version bumps, git commands that change state, changing `origin_verified` semantics or dispatch/receipt behaviour, weakening `--quote`, any SendMessage fallback, any path not listed.
