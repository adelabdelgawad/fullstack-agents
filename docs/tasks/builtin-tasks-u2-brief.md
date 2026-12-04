GOAL: Stop-guard and dashboard read built-in tasks from the mirror (task_mirror.as_ledger) when no ledger is bound.
TASK: docs/tasks/builtin-tasks.md#B2
PLAN: none: lead plan in docs/tasks/builtin-tasks.md "## Plan" -> Units -> U2; task_mirror.py (landed in U1) is the API, do not change it.
ALLOWED_PATHS:
plugins/fullstack-agents/scripts/lib/stop_guard.py
plugins/fullstack-agents/scripts/fsa-dashboard
dashboard/src/panel/TaskList.tsx
dashboard/src/panel/TaskList.test.ts
plugins/fullstack-agents/scripts/lib/dashboard-react/app.js
plugins/fullstack-agents/scripts/lib/dashboard-react/app.css
tests/dashboard/test_control_regressions.py
tests/dashboard/test_herdr_sessions.py

SITES:
- stop_guard.py:302 `ledger = load_tasks(session_id, cwd)` -> `load_tasks(...) or task_mirror.as_ledger(session_id)` (a load_tasks error or any bound ledger wins); :158-161 for format "builtin" say "Open built-in tasks remain: ..." and "Mark finished or abandoned tasks completed with TaskUpdate" instead of the ledger wording. continuation_line (:370) stays v2-only.
- fsa-dashboard:2835 same fallback; `_ledger_open` (:2728) also counts a format "builtin" dict with open counts (no `file`); :2966 already guards on `file`.
- TaskList.tsx:197-201: no `t.file` -> no /api/doc link, show "Built-in tasks" in place of relative_file; title falls back to "Tasks".
PATTERN: stop-guard decide tests in tests/dashboard/test_control_regressions.py:210 (self.ledger(), stop_guard.decide); dashboard state tests in tests/dashboard/test_herdr_sessions.py; vitest cases in dashboard/src/panel/TaskList.test.ts.
KNOWN-RED BASELINE: none; tests/dashboard green after U1.
ACCEPTANCE:
1. Unbound session with an open mirror task: decide() returns the built-in continuation text; all-completed mirror returns None; a bound ledger still wins — check: python3 -m unittest tests.dashboard.test_control_regressions expect: OK
2. build_state task_tracking falls back to as_ledger, and _ledger_open is true for open mirror tasks — check: python3 -m unittest tests.dashboard.test_herdr_sessions expect: OK
3. TaskList renders a builtin list without a file link — check: npm test expect: passed cwd: dashboard
4. Bundle rebuilt from source — check: npm run build expect: built in cwd: dashboard
5. No regressions — check: python3 -m unittest discover -s tests/dashboard expect: OK
KIND: code
DEPENDS:
plugins/fullstack-agents/scripts/lib/task_mirror.py
plugins/fullstack-agents/scripts/lib/task_tracking.py
plugins/fullstack-agents/scripts/lib/task_rules.py
SCOPE_WHY: the three consumers of load_tasks that show or hold on tasks, their tests and the built bundle
AFFECTED_TESTS:
tests/dashboard/test_control_regressions.py
tests/dashboard/test_herdr_sessions.py
dashboard/src/panel/TaskList.test.ts

BUILD: cd dashboard && npm run build
FORBIDDEN: other files; changing task_mirror.py; reading/writing ~/.claude/tasks; functions over 50 lines; git stash/reset/checkout.
