GOAL: A session sees, is asked about, and can change only requests it owns in the shared request inbox (cto:R215).
ROOT CAUSE (lead-verified): sessions sharing one project root share one coordination log. Stop-guard is already
session-scoped (request_inbox.py:273 oldest_unclassified). The leak: `request list` (request_inbox.py:376-391) and
`list --open` (:393) show every session's requests, and `classify` (:410), `link`, `done` accept any id with no owner
check, so session 563554d0 probed R2172/R2173 by number and classified b3119ea1's R2173. SessionStart's coordination
line (task_lifecycle.py:332 `_open_requests_part`) also lists every session's open requests.
TASK: docs/tasks/r215-request-ownership.md#RO-1
PLAN: none: lead-written fix plan, steps below
1. request_inbox.py: add `_owned(entry, session)` = entry["owner"] == session or entry["session"] == session.
   `cmd_classify`, `cmd_link`, `cmd_done` raise ValueError unless owned or `getattr(args, "any_session", False)`:
   "R2173 belongs to session b3119ea1, not this session: classify only your own requests (`fsa-task request list`);
   pass --any-session only to take over a predecessor's request after a handover". Add `--any-session`
   (dest any_session) to the classify, link and done parsers.
2. `cmd_list` (plain and `--open`): default only owned requests; `--all` (existing flag) shows every session's and
   then each plain entry carries "session" (owner). `--issues` behaviour unchanged.
3. `transfer_issues` also transfers still-owned requests of class unclassified/ambiguous (not done) from old to new
   session. `oldest_unclassified` keys on entry["owner"] instead of entry["session"] so a carried request holds the
   successor and no longer the predecessor; update its docstring and transfer_issues' docstring.
4. task_lifecycle.py `_open_requests_part(cwd, session_id)`: list only owned open requests (same format); others only
   as a count: "M open request(s) of other sessions (theirs to classify): `fsa-task request list --all`".
5. cto_route.py: the three `inbox.cmd_classify` Namespaces (≈:269, :325, :345) and the `cmd_done` Namespace (:347)
   set any_session=True (the CTO classifies across its own restarts and the dispatcher's id).
6. task-tracking.md "Requests, controls and revisions": document own-only list, `--all`, `--any-session`, handover carry.
ALLOWED_PATHS:
plugins/fullstack-agents/scripts/lib/request_inbox.py
plugins/fullstack-agents/scripts/lib/task_lifecycle.py
plugins/fullstack-agents/scripts/lib/cto_route.py
plugins/fullstack-agents/skills/task-flow/references/task-tracking.md
tests/dashboard/test_request_inbox.py
tests/dashboard/test_coordination_scenario.py
tests/dashboard/test_control_regressions.py
tests/dashboard/test_cto_route.py

KNOWN-RED BASELINE: none; the 4 suites below plus test_coordination_scenario/test_control_regressions pass now.
ACCEPTANCE:
1. New test class in test_request_inbox.py (PATTERN: RequestCliTests, `self.hook(..., session=...)`, `self.call`,
   `self.call_fail`): session A captures a spawn prompt carrying "[delivery abc] cto:R214"; for session B:
   `stop_guard` request hold / `oldest_unclassified` names nothing, `list` and `list --open` omit it, `classify`,
   `link`, `done` fail with "belongs to session"; A's list shows it and A can classify; B with `--all` sees it and
   with `--any-session` can classify.
2. transfer_issues carries A's unclassified request to C; afterwards oldest_unclassified(C) returns it, (A) does not.
3. Existing tests updated only where behaviour changed by design (scenario handover list -> `--all`; coordination
   line test -> own listed, other counted); every CTO close/dispatch/spawn test still passes.
BUILD: cd tests/dashboard && python3 -m unittest test_request_inbox test_stop_guard_transcript test_task_lifecycle test_cto_route test_coordination_scenario test_control_regressions
FORBIDDEN: no changes to capture/_replay/_duplicate, no new files besides tests in the listed paths, no version bump,
no commits, no edits to the codex plugin copy, functions < 50 lines.
