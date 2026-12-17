TASK: docs/tasks/r257-defaults.md#T2
GOAL: (a) CTO bug 5: a refused `fsa-cto spawn` must create nothing. Today spawn() opens the herdr tab, starts Claude and writes the card, and only then classify/claim raise "Request R<n> must be an open queued issue", leaving an idle empty tab. (b) Update one stale test to the new light-path wording.
PLAN: none: lead-written steps below
STEPS:
1. plugins/fullstack-agents/scripts/lib/request_inbox.py: add a small read-only check, e.g. `require_spawnable(root, rid)`, that folds the log once and raises the same ValueError messages classify+claim would raise for this request when classified "queued" with `any_session=True` (unknown id; status not open/in_progress, i.e. done or dropped). Reuse `_require`/`_fold` and the `_require_issue` status rule; do not duplicate its message text in a second literal (extract a shared helper if needed).
2. plugins/fullstack-agents/scripts/lib/cto_route.py `spawn()` (~line 226): call that check (against `cto_delivery.root()`) after argument validation and before `cto_session.snapshot(run)` / `_new_tab`, so a refused request makes no herdr call at all.
3. tests/dashboard/test_cto_route.py, next to `test_spawn_refuses_above_the_cap` (line 128, PATTERN): spawn on a closed request (`cmd_close` first) raises ValueError "must be an open queued issue" and the fake `run` records zero `tab create`/`workspace create` calls and no scope card is written; an unknown request id also creates nothing. Existing spawn tests keep passing.
4. tests/codex/test_workflow_paths.py:25-27 `test_light_path_drops_the_orchestration_overhead`: plugins/fullstack-agents/skills/task-flow/SKILL.md now reads "On the light path, skip the task ledger, `fsa-usage` calls and detailed guide. A single focused check may run inline. Tee its output to a log. Skip manual `team-board` calls". Assert those phrases ("skip the task ledger", "`fsa-usage` calls", "detailed guide", "A single focused check may run inline", "Skip manual `team-board` calls") instead of the old "no ..." phrases. Do not edit SKILL.md.

ALLOWED_PATHS:
plugins/fullstack-agents/scripts/lib/request_inbox.py
plugins/fullstack-agents/scripts/lib/cto_route.py
tests/dashboard/test_cto_route.py
tests/codex/test_workflow_paths.py

AUTHORITATIVE: docs/CTO_ROUTER_DESIGN.md; AGENTS.md.
KNOWN-RED: tests.dashboard.test_task_format_v2 test_legacy_verifying_and_duplicate_batches_are_refused and tests.dashboard.test_task_tracking test_cli_environment_default_and_copied_codex_entrypoint fail on HEAD already; leave them.
ACCEPTANCE:
1. `python3 -m unittest tests.dashboard.test_cto_route tests.dashboard.test_request_inbox` passes.
2. `PYTHONPATH=tests/codex python3 -m unittest tests.codex.test_workflow_paths` passes.
BUILD: python3 -m unittest tests.dashboard.test_cto_route tests.dashboard.test_request_inbox
FORBIDDEN: any other path, version bumps, git commands that change state, the Codex bundle (the lead rebuilds it).
