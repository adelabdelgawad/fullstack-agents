# Task tracking on Claude Code built-in tasks

Design: `docs/BUILTIN_TASKS_PLAN.md` (§2a phase 0 results, §3 target). Deploy class: plugin release + restart of the
shared dashboard (8766) under team-coordination. No migrations.

## Plan

Outcome: a session that tracks work with TaskCreate/TaskUpdate shows those tasks on the dashboard, is held open by the
stop-guard while they are open, keeps them across `/clear`, and cannot mark a ledger-linked task completed without
passing evidence. Full-path ledgers keep evidence, blockers and checkpoints and win when bound.

Mirror API (fixed before dispatch; U1 implements, U2 consumes) — `scripts/lib/task_mirror.py`:
- `record(payload)`: PostToolUse for TaskCreate|TaskUpdate|TaskList. Only `tool_response` success changes state:
  create adds `{id, subject, description, status:"pending", blockedBy:[]}`; update applies `statusChange.to`,
  `deleted` removes, `subject`/`description`/`addBlockedBy` from `tool_input` when listed in `updatedFields`;
  list replaces id/subject/status/blockedBy (keeps descriptions). Invalid session id or payload: no-op, exit 0.
  File `<FSA_TASKS_DIR or ~/.local/state/fullstack-agents/tasks>/mirror/<session_id>.json`, atomic, locked, ≤200 tasks.
- `load(session_id) -> dict` (`{}` when none); `as_ledger(session_id) -> dict`: the `load_tasks` legacy shape
  (`format:"builtin"`, `title`, `updated`, `items[{id,status,title,note,owner,activity,active_until,is_active}]`,
  `counts`, `total`, `completed`, `active:0`, no `file`); `completed`→`done`; open blockers go in `note`.
- `session_end(payload)` with `reason=="clear"`: record `{session_id}` under `mirror/handoff/<pid>-<start>.json`
  (identity as `task_lifecycle._own_identity`); `session_start(payload)` with `source=="clear"`: consume the record
  for this process and copy the old mirror to the new session id. CLI: `python3 -I task_mirror.py
  record|session-end|session-start|completed` reading the hook payload on stdin.
- `completed(payload)` (TaskCompleted): if the session has a bound v2 ledger and `task_subject` starts with a ledger
  row id followed by `:` or space, run `task_evidence.build_report` for that row; when not ok, print the blocking
  lines to stderr and exit 2. Otherwise exit 0. Never blocks on its own errors (fail open, message on stderr).

Units:
- U1 (Codex): `task_mirror.py` + `tests/dashboard/test_task_mirror.py`. Write set disjoint from U2.
- U2 (Codex, after U1 lands): consumers — `stop_guard.py` and `fsa-dashboard` use `load_tasks(...) or
  as_ledger(...)`; `dashboard/src/panel/TaskList.tsx` renders a task list without `file` (no link) and rebuilds
  `dashboard-react/app.js`; tests in `tests/dashboard/test_stop_guard_*`, `test_herdr_sessions.py`, `TaskList.test.ts`.
- Lead: `hooks/hooks.json` (PostToolUse `TaskCreate|TaskUpdate|TaskList`, TaskCompleted), one line each in
  `hooks/session-end` and `hooks/session-task`; docs (`task-tracking.md`, task-flow SKILL, plan/design docs);
  `CLAUDE_CODE_ENABLE_TODO_TOOLS=1` in user settings; release.

Acceptance (whole deliverable): unit suites above green; full `tests/dashboard` suite green; a live interactive spike
session (plugin enabled) shows tasks on the dashboard API, survives `/clear`, and a GATED ledger row blocks completion.
Risks: `PreToolUse Agent|Task` matcher (scan-gate, agent-model) may match task tools — verify in the live spike.
B5 (retire): park/adopt/recovery/candidates/ownership still serve ledgers, which keep evidence — not deletable in this
change; report, do not delete.

<!-- fsa:tasks:start -->
| ID | Status | Task | Note | Owner | Activity | Active until | Parent |
| --- | --- | --- | --- | --- | --- | --- | --- |
| B1 | in_progress | Mirror: PostToolUse writer, /clear carry-over, dashboard reads it |  |  |  |  |  |
| B2 | pending | Stop-guard counts open built-in tasks |  |  |  |  |  |
| B3 | pending | Done gate in TaskCompleted hook |  |  |  |  |  |
| B4 | pending | Docs: task-tracking reference, design doc, env enablement, release |  |  |  |  |  |
| B5 | pending | Retire replaced ledger modules |  |  |  |  |  |
<!-- fsa:tasks:end -->

## Task log
<!-- fsa:log:start -->
- 2026-12-04T13:53:32Z - init
<!-- fsa:log:end -->
