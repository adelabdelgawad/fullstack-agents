GOAL: Repair U2: the Codex bundle copies stop_guard.py without task_mirror.py (integrations/codex/scripts/build.py:237), so the top-level `import task_mirror` breaks 23 tests in tests/codex. Codex stays on the Markdown ledger.
TASK: docs/tasks/builtin-tasks.md#B2
PLAN: none: lead repair; remove the module-level `import task_mirror` (stop_guard.py:17); in decide() (~stop_guard.py:309) fall back to the mirror only when `engine != "codex"`, through a small helper that imports task_mirror lazily and returns {} on ImportError.
ALLOWED_PATHS:
plugins/fullstack-agents/scripts/lib/stop_guard.py
tests/dashboard/test_control_regressions.py

PATTERN: the builtin-task decide tests U2 added in tests/dashboard/test_control_regressions.py; add one: engine "codex" with an open mirror task and no ledger returns None.
KNOWN-RED BASELINE: tests/dashboard green (742); tests/codex: these 23 failures, e.g. "ModuleNotFoundError: No module named 'task_mirror'" from bundle/scripts/stop_guard.py line 17.
ACCEPTANCE:
1. Codex bundle stop-guard works again — check: python3 -m unittest discover -s tests/codex expect: OK
2. Claude sessions still fall back to the mirror; codex engine does not — check: python3 -m unittest tests.dashboard.test_control_regressions expect: OK
3. No regressions — check: python3 -m unittest discover -s tests/dashboard expect: OK
KIND: code
DEPENDS:
plugins/fullstack-agents/scripts/lib/task_mirror.py
integrations/codex/scripts/build.py
SCOPE_WHY: stop-guard is shared with the Codex bundle built by build.py; its tests cover both engines
AFFECTED_TESTS:
tests/dashboard/test_control_regressions.py
tests/codex/test_integration.py

BUILD: python3 -m py_compile plugins/fullstack-agents/scripts/lib/stop_guard.py
FORBIDDEN: other files; copying task_mirror into the Codex bundle; git stash/reset/checkout.
