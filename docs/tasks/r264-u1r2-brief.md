TASK: docs/tasks/r264-relayed-approval.md#T2
GOAL: Repair 2 of R264 from the verified Opus review: only the CTO session may queue or send a blocker relay; queued answers survive herdr outages and failed prompts; a newer answer supersedes an older queued one; legacy over-cap answers fail closed.
PLAN: none: lead-verified review findings, steps below
STEPS (plugins/fullstack-agents/scripts/lib/cto_route.py unless named):
1. CTO-only: in `cmd_relay`, for `--blocker` and for `--flush`, take `snap = cto_session.snapshot()` once and require `_coordinator(snap)` (same resolver `cmd_dispatch` uses, ~line 187). If it returns None, raise ValueError("relay --blocker/--flush runs only in the CTO session") before any log write or herdr call. The print-only relay (no --blocker) stays unchanged. Pass `snap` into `_flush_answers(snap)` instead of re-reading the snapshot per entry.
2. Outage: if the snapshot is None (herdr down), `_flush_answers` returns {"ok": False, "error": "herdr snapshot unavailable", "results": []} and writes no `cto.stale`. Only a live snapshot whose pane for that session differs (or is missing) marks stale.
3. Supersede: key pending queued entries by (session, blocker), not (id, session, blocker). The latest `cto.queued` for a (session, blocker) wins; an earlier one under another R<n> is dropped without delivery. A `cto.stale`, or a `cto.sent` with via=pane, for that (session, blocker) clears it.
4. Failed flush prompt: when `_send_answer` fails inside `_flush_answers`, append a new `cto.queued` with the same id/blocker/pane/reason/note, so a later `--flush` retries it (the result still says failed).
5. Revert the unrelated quote change: `LIVE_STATES = ("active", "idle")` (double quotes, as at HEAD).
6. plugins/fullstack-agents/scripts/lib/request_inbox.py `_relay_evidence` (~line 138): also fail closed when `len(answer["text"].encode("utf-8")) >= CAP_BYTES` (entries logged before the `truncated` flag existed).
7. Tests (PATTERN: test_unknown_pane_queues_answer_until_done and test_queued_answer_is_permanently_stale_after_pane_move in tests/dashboard/test_cto_route.py; patch `cto_route._coordinator` to return a CTO pane in existing relay tests' setUp): non-CTO caller is refused for --blocker and --flush with no log write and no herdr call; None snapshot on flush writes no stale and later delivers; two queued answers for one blocker deliver only the newer; failed flush prompt is retried by the next flush (one more prompt). In tests/dashboard/test_request_inbox.py: a legacy CTO answer of exactly CAP_BYTES without the flag is not verified (PATTERN: the existing truncated-answer test there).
8. docs/CTO_ROUTER_DESIGN.md §4.4: one sentence each: only the CTO session can run relay --blocker/--flush; a newer queued answer for the same blocker replaces the older; a failed queued prompt stays queued.

ALLOWED_PATHS:
plugins/fullstack-agents/scripts/lib/cto_route.py
plugins/fullstack-agents/scripts/lib/request_inbox.py
tests/dashboard/test_cto_route.py
tests/dashboard/test_request_inbox.py
docs/CTO_ROUTER_DESIGN.md

AUTHORITATIVE: docs/tasks/r264-plan.md; docs/CTO_ROUTER_DESIGN.md §4.4.
KNOWN-RED: none in the targeted modules.
ACCEPTANCE:
1. `python3 -m unittest tests.dashboard.test_cto_route tests.dashboard.test_request_inbox tests.dashboard.test_task_blockers` passes, including the new tests.
2. `git diff 49e6c2b -- plugins/fullstack-agents/scripts/lib/cto_route.py | grep LIVE_STATES` prints nothing.
BUILD: python3 -m unittest tests.dashboard.test_cto_route tests.dashboard.test_request_inbox
FORBIDDEN: any path outside ALLOWED_PATHS, other logic changes, editing plugins/fullstack-agents-codex/, git commands that change state.
