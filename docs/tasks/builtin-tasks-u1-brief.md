GOAL: New module mirroring Claude Code's built-in task list per session, carried across /clear, with a TaskCompleted evidence gate.
TASK: docs/tasks/builtin-tasks.md#B1
PLAN: none: lead plan in docs/tasks/builtin-tasks.md "## Plan" -> "Mirror API"; implement it exactly (record, load, as_ledger, session_end, session_start, completed, CLI); observed payload shapes are listed there.
ALLOWED_PATHS:
plugins/fullstack-agents/scripts/lib/task_mirror.py
tests/dashboard/test_task_mirror.py

SITES (reuse, never copy): task_tracking._state_dir (lib/task_tracking.py:36), _atomic (:228), SID (:32); task_lifecycle._own_identity (lib/task_lifecycle.py:40), _bound_ledger (:225), _prune_parked (:116, pattern for handoff pruning); task_evidence.cmd_verify steps (lib/task_evidence.py:744-755), load_block, build_report (:701); task_rules status names (pending, in_progress, done).
PATTERN: tests/dashboard/test_task_lifecycle.py (module loading, FSA_TASKS_DIR tempdir, CLAUDE_PID mocking); test ledger with an accepted spec: tests/dashboard/test_task_evidence.py.
KNOWN-RED BASELINE: none; tests/dashboard was 725 green at 4957510.
ACCEPTANCE:
1. record: create/update(status, subject, deleted, addBlockedBy)/list round-trip through load; failed or malformed results change nothing; `updated` unchanged when a list repeats the stored set — check: python3 -m unittest tests.dashboard.test_task_mirror expect: OK
2. as_ledger: format "builtin", completed->done, counts/total/completed, no "file"; {} for unknown session — check: python3 -m unittest tests.dashboard.test_task_mirror expect: OK
3. /clear: session_end(reason clear) then session_start(source clear) with one mocked identity copies the mirror to the new id once; other reasons, missing identity, missing mirror and records over 300 s do nothing; nothing on stdout — check: python3 -m unittest tests.dashboard.test_task_mirror expect: OK
4. completed: exit 2 + blocking lines on stderr for "<ROW>: ..." when ROW has a recorded spec whose report is not ok; exit 0 for rows without a spec, steps, unrelated subjects, unbound sessions, legacy ledgers and internal errors — check: python3 -m unittest tests.dashboard.test_task_mirror expect: OK
5. CLI `python3 -I task_mirror.py record|session-end|session-start|completed` reads stdin JSON; invalid JSON exits 0 — check: python3 -m unittest tests.dashboard.test_task_mirror expect: OK
6. No regressions — check: python3 -m unittest discover -s tests/dashboard expect: OK
KIND: code
DEPENDS:
plugins/fullstack-agents/scripts/lib/task_tracking.py
plugins/fullstack-agents/scripts/lib/task_lifecycle.py
plugins/fullstack-agents/scripts/lib/task_evidence.py
plugins/fullstack-agents/scripts/lib/task_rules.py
SCOPE_WHY: new module and its tests; checks import the task libs it reuses
AFFECTED_TESTS:
tests/dashboard/test_task_mirror.py

BUILD: python3 -m py_compile plugins/fullstack-agents/scripts/lib/task_mirror.py
FORBIDDEN: other files; reading/writing ~/.claude/tasks; network; functions over 50 lines; git stash/reset/checkout.
