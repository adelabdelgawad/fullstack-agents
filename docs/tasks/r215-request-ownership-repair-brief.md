GOAL: Repair round 1 for cto:R215 (request ownership). The first round's uncommitted diff is in the tree; keep it and
fix the three lead-verified gaps below.
TASK: docs/tasks/r215-request-ownership.md#RO-1
PLAN: none: lead-verified review findings, steps below
1. task_mirror.py `session_end` (:167): the handoff file is written only when the session has a ledger or an owned
   open queued Issue, so a session whose only unfinished work is an unclassified or ambiguous request leaves it
   stranded on the dead session after /clear. Also write the handoff when any `request_inbox.open_requests(cwd)`
   entry has `owner == session_id` and `_done is None`. Keep it in one helper so the function stays short.
2. test_coordination_scenario.py: `test_scenario_survives_a_clear_handover_to_a_new_session` calls
   `task_lifecycle._session_start` for S2 without the transfer the real `session-task` hook runs first
   (hooks/session-task runs task_mirror session-start, then task_lifecycle session-start). Before line ~206 run the
   real order: under `patch.object(task_mirror.task_lifecycle, "_own_identity", return_value=(1, 2))` call
   `task_mirror.session_end({"session_id": S1, "reason": "clear", "cwd": ...})` and `task_mirror.session_start(
   {"session_id": S2, "source": "clear", "cwd": ...})` (PATTERN: tests/dashboard/test_issues.py:93-97). Then assert
   the line lists `f'{r1} unclassified "Please investigate why the row X build is failing."'` as S2's own and has no
   "of other sessions" part. Keep `--all` in assert_requests_after_handover unless S2 now owns all four.
   Do not skip or weaken other assertions.
3. request_inbox.py `_open_brief` (:416): with `--all`, every line names the owner (` -> <owner[:8]>`), not only
   transferred ones. Pass the flag in from `cmd_list`; without `--all` behaviour is unchanged.
4. test_issues.py: add a test like test_clear_without_mirror_transfers_issues where "old" has only an unclassified
   request (no ledger, no Issue); after session_end/session_start, `request_inbox.oldest_unclassified(root, "new")`
   returns it and `(root, "old")` returns None. Add a test_request_inbox.py assertion that `list --open --all` from
   another session shows the owner prefix.
ALLOWED_PATHS:
plugins/fullstack-agents/scripts/lib/task_mirror.py
plugins/fullstack-agents/scripts/lib/request_inbox.py
tests/dashboard/test_coordination_scenario.py
tests/dashboard/test_issues.py
tests/dashboard/test_request_inbox.py

KNOWN-RED BASELINE: none; the BUILD suites pass on the current tree.
ACCEPTANCE:
1. The new test_issues test fails without step 1 and passes with it.
2. The scenario test runs session_end/session_start and asserts r1 is listed as S2's own open request.
3. BUILD passes.
BUILD: cd tests/dashboard && python3 -m unittest test_request_inbox test_stop_guard_transcript test_task_lifecycle test_cto_route test_coordination_scenario test_control_regressions test_issues test_task_mirror
FORBIDDEN: no changes to capture/_replay/_duplicate or cto_route, no new files, no version bump, no commits, no edits
to the codex plugin copy, functions < 50 lines.
