TASK: docs/tasks/r264-relayed-approval.md#T2
GOAL: Repair U1: a relay to a worker whose herdr pane reports `done` (turn ended, waiting at the prompt) must be delivered, not queued forever.
PLAN: none: lead-verified audit finding, steps below
STEPS:
1. Live `herdr pane list` reports agent_status values idle, done, working, unknown. `done` means the agent finished its turn and accepts a prompt, exactly like `idle`.
2. In plugins/fullstack-agents/scripts/lib/cto_route.py add one module constant `READY = ("idle", "done")` and use it at both delivery checks: `_flush_answers` (now `== "idle"`, ~line 330) and `cmd_relay` (now `!= "idle"`, ~line 353). `working` and `unknown` keep queuing. Change nothing else in the logic.
3. Tests in tests/dashboard/test_cto_route.py: a pane with agent_status `done` is delivered immediately by `relay --blocker` (one prompt, state sent); a queued answer is flushed when the pane turns `done`; `unknown` queues. PATTERN: the existing tests test_busy_answer_flushes_once_on_idle_with_note_outside_words and test_no_pane_refuses_without_message in the same file.
4. docs/CTO_ROUTER_DESIGN.md §4.4: "A busy pane queues the answer" -> say a working or unknown pane queues it and an idle or done pane receives it.

ALLOWED_PATHS:
plugins/fullstack-agents/scripts/lib/cto_route.py
tests/dashboard/test_cto_route.py
docs/CTO_ROUTER_DESIGN.md

AUTHORITATIVE: docs/tasks/r264-plan.md site 1; docs/CTO_ROUTER_DESIGN.md §4.4.
KNOWN-RED: none in the three targeted modules (132 tests pass now).
ACCEPTANCE:
1. `python3 -m unittest tests.dashboard.test_cto_route tests.dashboard.test_request_inbox tests.dashboard.test_task_blockers` passes, including the new tests.
2. `grep -n '"idle"' plugins/fullstack-agents/scripts/lib/cto_route.py` shows only the READY constant.
BUILD: python3 -m unittest tests.dashboard.test_cto_route
FORBIDDEN: any path outside ALLOWED_PATHS, other logic changes, editing plugins/fullstack-agents-codex/, git commands that change state.
