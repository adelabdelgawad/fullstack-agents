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
  Observed payloads (phase 0 log): create `tool_response.task{id,subject,description}` (no `success` key; success =
  `task` present); update `tool_input.taskId`, `tool_response{success, taskId, updatedFields, statusChange?{from,to}}`,
  `success:false` on a blocked completion; list `tool_response.tasks[{id,subject,status,blockedBy}]`. `deleted`
  untested: treat `tool_input.status=="deleted"` with success as removal. `updated` changes only when the stored
  task set actually changes (stop-guard no-progress signature, stop_guard.py:309).
  File `<FSA_TASKS_DIR or ~/.local/state/fullstack-agents/tasks>/mirror/<session_id>.json`, atomic, locked, ≤200 tasks.
- `load(session_id) -> dict` (`{}` when none); `as_ledger(session_id) -> dict`: the `load_tasks` legacy shape
  (`format:"builtin"`, `title`, `updated`, `items[{id,status,title,note,owner,activity,active_until,is_active}]`,
  `counts`, `total`, `completed`, `active:0`, no `file`); `completed`→`done`; open blockers go in `note`.
- `session_end(payload)` with `reason=="clear"`: record `{session_id}` under `mirror/handoff/<pid>-<start>.json`
  (identity as `task_lifecycle._own_identity`); `session_start(payload)` with `source=="clear"`: consume the record
  for this process and copy the old mirror to the new session id (no old mirror: nothing; records older than 300 s
  are pruned, as `_prune_parked`). Never print to stdout (session-task injects stdout). `sys.path` gets the lib dir
  (run with `-I`), as task_lifecycle.py does. CLI: `python3 -I task_mirror.py
  record|session-end|session-start|completed` reading the hook payload on stdin.
- `completed(payload)` (TaskCompleted, fires before the update lands): `task_lifecycle._bound_ledger(session_id)`
  gives (root, path); the ledger must be v2; `task_subject` must start with a row id followed by `:` or space; the row
  must be a deliverable (no parent) **with a recorded spec** (`load_block(text)["deliverables"]` has the id) — rows
  without a spec are never gated. Then `build_report(root, block, id, path)` (same steps as `cmd_verify`,
  task_evidence.py:744); when not ok, print the blocking lines to stderr and exit 2 (a `deliverable_state` error is a
  gate result, as in stop_guard). Otherwise exit 0. Its own exceptions fail open (exit 0, message on stderr).

Units:
- U1 (Codex): `task_mirror.py` + `tests/dashboard/test_task_mirror.py`. Write set disjoint from U2.
- U2 (Codex, after U1 lands): consumers — `stop_guard.py` and `fsa-dashboard` use `load_tasks(...) or
  as_ledger(...)`; `dashboard/src/panel/TaskList.tsx` renders a task list without `file` (no link) and rebuilds
  `dashboard-react/app.js`; `fsa-dashboard` `_ledger_open` (~L2731) counts open mirror tasks; stop-guard copy says
  "built-in tasks" / "mark them completed with TaskUpdate" for `format:"builtin"` (stop_guard.py:158-161); a
  `load_tasks` error or any bound ledger wins over the mirror; tests in `tests/dashboard/test_stop_guard_*`, `test_herdr_sessions.py`, `TaskList.test.ts`.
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
| B1 | done | Mirror: PostToolUse writer, /clear carry-over, dashboard reads it | task_mirror.py + hook wiring; live: mirror written, /clear carried to new id, dashboard as_ledger shows it | lead |  |  |  |
| B2 | done | Stop-guard counts open built-in tasks | stop-guard falls back to mirror (Claude only); live: 'Open built-in tasks remain' on unbound session; codex suite 254 OK | lead |  |  |  |
| B3 | done | Done gate in TaskCompleted hook | TaskCompleted gate; unit tests + live block of G1 |  |  |  |  |
| B4 | done | Docs: task-tracking reference, design doc, env enablement, release |  |  |  |  |  |
| B5 | skipped | Retire replaced ledger modules | not deletable in this change; reported to user (D2) |  |  |  |  |
<!-- fsa:tasks:end -->

<!-- fsa:checkpoint:start -->
```json
{
  "approvals": [
    {
      "at": "2026-12-04T13:40:00Z",
      "clarity": "explicit",
      "kind": "task",
      "quote": "yes run phase 0, keep codex on markdown",
      "scope": "phase 0 spike; Codex stays on Markdown",
      "used": true
    },
    {
      "at": "2026-12-04T13:52:00Z",
      "clarity": "ambiguous",
      "kind": "task",
      "quote": "finish it all",
      "scope": "implement phases 1-5 of docs/BUILTIN_TASKS_PLAN.md",
      "used": false
    }
  ],
  "blockers": [],
  "constraints": [
    "Commit and push directly on main, linear history (AGENTS.md)",
    "Never read/write ~/.claude/tasks files in product code",
    "Stage explicit paths only",
    "Dispatch from live tree needs FSA_ACCEPT_PLUGIN_CHANGE=1 (deliberate plugin development)"
  ],
  "decisions": [
    {
      "id": "D1",
      "source": "~/.claude/settings.json env",
      "text": "Implementer is Codex (user env FSA_IMPLEMENTER=codex); lifecycle/new-module code delegated; lead wires hooks and writes docs"
    },
    {
      "id": "D2",
      "source": "plugins/fullstack-agents/scripts/lib/task_evidence.py:1-30",
      "text": "Phase 5 deletion not done: evidence/blockers/checkpoints live in ledger Markdown, so park/adopt/ownership still needed; report to user"
    },
    {
      "id": "D3",
      "source": "docs/BUILTIN_TASKS_PLAN.md section 2a",
      "text": "Mirror fed only by PostToolUse on TaskCreate|TaskUpdate|TaskList; TaskCompleted is the done gate only"
    },
    {
      "id": "D4",
      "source": "team-coordination rule",
      "text": "Release + dashboard 8766 restart need team-coordination; confirm the shared restart with the user"
    }
  ],
  "done": [
    {
      "evidence": "commit 4957510",
      "text": "Dashboard placeholder-card bug fixed"
    },
    {
      "evidence": "commit f75f7f8",
      "text": "Plan written"
    },
    {
      "evidence": "commit f95d8d3",
      "text": "Phase 0 spike GO"
    },
    {
      "evidence": "docs/tasks/builtin-tasks.md ## Plan, commit 04ef031",
      "text": "Implementation plan with fixed mirror API"
    },
    {
      "evidence": "docs/tasks/builtin-tasks.md ## Plan",
      "text": "Plan-lens review; confirmed gaps fixed in ## Plan (spec-only gate, payload shapes, updated stability, handoff prune)"
    },
    {
      "evidence": "commit 017acce",
      "text": "U1 task_mirror.py (Codex), U2 consumers (Codex), U2 repair: Claude-only lazy mirror fallback so the Codex bundle works"
    },
    {
      "evidence": "commit 017acce",
      "text": "Hook wiring: hooks/task-mirror, PostToolUse TaskCreate|TaskUpdate|TaskList, TaskCompleted, session-end/session-task lines"
    },
    {
      "evidence": "commit 017acce",
      "text": "Docs: task-tracking 'Built-in task list', task-flow SKILL line, BUILTIN_TASKS_PLAN §8, TASK_LIFECYCLE_DESIGN §16"
    },
    {
      "evidence": "ledger EVID block",
      "text": "Tests: dashboard 743 OK, codex 254 OK, vitest 252 OK; B1-B3 checks recorded pass"
    },
    {
      "evidence": "/home/adel/.claude/projects/-tmp-claude-1000-s-305896541635-scratchpad-live-repo/",
      "text": "Live interactive spike (Haiku, --plugin-dir working tree): mirror written, TaskCompleted blocked G1, /clear copied mirror to new id, stop-guard 'Open built-in tasks remain', no Agent|Task matcher misfire"
    }
  ],
  "evidence": [
    "docs/BUILTIN_TASKS_PLAN.md",
    "docs/tasks/builtin-tasks.md",
    "Tests: dashboard 743 OK, codex 254 OK, vitest 252 OK (ledger EVID block holds recorded checks)"
  ],
  "goal": "Build fullstack-agents task tracking on Claude Code's built-in task list (phases 1-4 of docs/BUILTIN_TASKS_PLAN.md); Codex stays on the Markdown ledger",
  "identity": {
    "branch": "main",
    "checkout": "/home/adel/workspace/fullstack-agents",
    "detached": false,
    "head": "09f3501e1573dcf80f8d60f684a0c159a825a7f9",
    "root": "/home/adel/workspace/fullstack-agents",
    "schema": 1,
    "session_id": "9faf1171-d5c9-4b99-b000-11ae1b9fc9f9",
    "task_id": "builtin-tasks",
    "written_at": "2026-12-04T14:32:09.989469Z"
  },
  "next": {
    "action": "B4: bump version 3.119.5->3.120.0 in .claude-plugin/marketplace.json, plugins/fullstack-agents/.claude-plugin/plugin.json, plugins/fullstack-agents-codex/.codex-plugin/plugin.json; commit 'release 3.120.0: ...'; push main; fsa-release export HEAD; add CLAUDE_CODE_ENABLE_TODO_TOOLS=1 to ~/.claude/settings.json env; ask user to confirm 8766 dashboard restart (D4) then team-board lock deploy/restart/note; mark B4 done; fsa-task close",
    "owner": "lead"
  },
  "scope": {
    "in": [
      "scripts/lib/task_mirror.py (new)",
      "stop_guard.py and fsa-dashboard consumers",
      "dashboard TaskList.tsx + app.js rebuild",
      "hooks.json, hooks/session-end, hooks/session-task wiring",
      "docs: task-tracking.md, task-flow SKILL, BUILTIN_TASKS_PLAN.md, TASK_LIFECYCLE_DESIGN.md",
      "CLAUDE_CODE_ENABLE_TODO_TOOLS=1 in ~/.claude/settings.json env",
      "release"
    ],
    "out": [
      "Codex plugin (plugins/fullstack-agents-codex) and its tasks.py",
      "deleting park/adopt/recovery/candidates/ownership modules (ledgers still hold evidence)"
    ]
  },
  "status": "completed",
  "verification": []
}
```
<!-- fsa:checkpoint:end -->

## Task log
<!-- fsa:log:start -->
- 2026-12-04T13:53:32Z - init
- 2026-12-04T13:58:06Z B5 status from="pending" to="skipped" reason="D2: ledgers still hold evidence/blockers/checkpoints; park/adopt/ownership stay"
- 2026-12-04T13:59:04Z B1 accept reason="" invalidated="" brief="docs/tasks/builtin-tasks-u1-brief.md"
- 2026-12-04T13:59:32Z B1 accept reason="" invalidated="" brief="docs/tasks/builtin-tasks-u1-brief.md"
- 2026-12-04T14:02:51Z B1 status from="in_progress" to="verifying" reason=""
- 2026-12-04T14:04:11Z B2 accept reason="" invalidated="" brief="docs/tasks/builtin-tasks-u2-brief.md"
- 2026-12-04T14:04:14Z B2 status from="pending" to="in_progress" reason=""
- 2026-12-04T14:04:48Z B1 block kind="worker" rows="B1,B3,B4"
- 2026-12-04T14:06:20Z B2 block kind="worker" rows="B2"
- 2026-12-04T14:13:15Z B2 accept reason="" invalidated="" brief="docs/tasks/builtin-tasks-u2r-brief.md"
- 2026-12-04T14:14:25Z B1 withdraw kind="worker" reason="worker run finished and audited; lead resumes the rows"
- 2026-12-04T14:14:25Z B1 status from="blocked" to="verifying" reason="blocker B1 withdrawn"
- 2026-12-04T14:14:25Z B3 status from="blocked" to="pending" reason="blocker B1 withdrawn"
- 2026-12-04T14:14:25Z B4 status from="blocked" to="pending" reason="blocker B1 withdrawn"
- 2026-12-04T14:14:25Z B2 withdraw kind="worker" reason="worker run finished and audited; lead resumes the rows"
- 2026-12-04T14:14:25Z B2 status from="blocked" to="in_progress" reason="blocker B2 withdrawn"
- 2026-12-04T14:19:24Z B1 check_start check="BUILD" run="4e7df9c2265659e369c8617a826df2ef"
- 2026-12-04T14:19:24Z B1 check_finish check="BUILD" run="4e7df9c2265659e369c8617a826df2ef" result="pass" executor="tool" reason=""
- 2026-12-04T14:19:24Z B1 check_start check="C1" run="9767728440cbdc003dd73321ab6da4b3"
- 2026-12-04T14:19:25Z B1 check_finish check="C1" run="9767728440cbdc003dd73321ab6da4b3" result="pass" executor="tool" reason=""
- 2026-12-04T14:19:25Z B1 check_start check="C2" run="5bfe8a0946980b45027600aa755d68c3"
- 2026-12-04T14:19:26Z B1 check_finish check="C2" run="5bfe8a0946980b45027600aa755d68c3" result="pass" executor="tool" reason=""
- 2026-12-04T14:19:26Z B1 check_start check="C3" run="d304f2176a945475385b3d86388b8ed6"
- 2026-12-04T14:19:27Z B1 check_finish check="C3" run="d304f2176a945475385b3d86388b8ed6" result="pass" executor="tool" reason=""
- 2026-12-04T14:19:27Z B1 check_start check="C4" run="2b8a4c7952c06f2c7ad64800cb9696f1"
- 2026-12-04T14:19:28Z B1 check_finish check="C4" run="2b8a4c7952c06f2c7ad64800cb9696f1" result="pass" executor="tool" reason=""
- 2026-12-04T14:19:28Z B1 check_start check="C5" run="32e986049d1173d873ccb26bb3612165"
- 2026-12-04T14:19:28Z B1 check_finish check="C5" run="32e986049d1173d873ccb26bb3612165" result="pass" executor="tool" reason=""
- 2026-12-04T14:19:28Z B1 check_start check="C6" run="e91fbfefc2275d55de072707e33c1753"
- 2026-12-04T14:19:29Z B1 check_finish check="C6" run="e91fbfefc2275d55de072707e33c1753" result="fail" executor="tool" reason=""
- 2026-12-04T14:19:29Z B2 check_start check="BUILD" run="60187bd5a7352acce9e775544203977d"
- 2026-12-04T14:19:29Z B2 check_finish check="BUILD" run="60187bd5a7352acce9e775544203977d" result="pass" executor="tool" reason=""
- 2026-12-04T14:19:29Z B2 check_start check="C1" run="3b568675441615ece73d42baedb2f6aa"
- 2026-12-04T14:21:30Z B2 check_finish check="C1" run="3b568675441615ece73d42baedb2f6aa" result="pass" executor="tool" reason=""
- 2026-12-04T14:21:30Z B2 check_start check="C2" run="8375ced0323263a7f3d38f522b306126"
- 2026-12-04T14:21:31Z B2 check_finish check="C2" run="8375ced0323263a7f3d38f522b306126" result="pass" executor="tool" reason=""
- 2026-12-04T14:21:31Z B2 check_start check="C3" run="c68b2135ee5f014ad9d2987977a61352"
- 2026-12-04T14:21:31Z B2 check_finish check="C3" run="c68b2135ee5f014ad9d2987977a61352" result="fail" executor="tool" reason=""
- 2026-12-04T14:21:31Z B2 check_start check="C4" run="10cce57c96ec2c826317afb982b93f59"
- 2026-12-04T14:21:41Z B2 check_finish check="C4" run="10cce57c96ec2c826317afb982b93f59" result="pass" executor="tool" reason=""
- 2026-12-04T14:21:41Z B2 check_start check="C5" run="cfec3017846f49017a308796f18c60e8"
- 2026-12-04T14:21:41Z B2 check_finish check="C5" run="cfec3017846f49017a308796f18c60e8" result="fail" executor="tool" reason=""
- 2026-12-04T14:21:53Z B1 accept reason="fix suite command" invalidated="C6" brief="docs/tasks/builtin-tasks-u1-brief.md"
- 2026-12-04T14:21:53Z B2 accept reason="fix suite command" invalidated="BUILD,C1,C2,C3,C4,C5" brief="docs/tasks/builtin-tasks-u2-brief.md"
- 2026-12-04T14:21:53Z B2 accept reason="repair checks" invalidated="BUILD,C1,C2,C3,C4,C5" brief="docs/tasks/builtin-tasks-u2r-brief.md"
- 2026-12-04T14:21:59Z B1 check_start check="C6" run="118cc8f27c71ef42e875d5f437d7174e"
- 2026-12-04T14:22:57Z B1 check_finish check="C6" run="118cc8f27c71ef42e875d5f437d7174e" result="pass" executor="tool" reason=""
- 2026-12-04T14:22:57Z B2 check_start check="C3" run="627696e5cd6892c4b794a118b4bc3a68"
- 2026-12-04T14:23:55Z B2 check_finish check="C3" run="627696e5cd6892c4b794a118b4bc3a68" result="pass" executor="tool" reason=""
- 2026-12-04T14:23:55Z B2 check_start check="C5" run="e2505a672bd0caef6de20634c238743e"
- 2026-12-04T14:24:53Z B2 check_finish check="C5" run="e2505a672bd0caef6de20634c238743e" result="pass" executor="tool" reason=""
- 2026-12-04T14:24:58Z B1 status from="verifying" to="done" reason=""
- 2026-12-04T14:24:58Z B1 done_gate accepted="BUILD, C1, C2, C3, C4, C5, C6"
- 2026-12-04T14:24:58Z B2 status from="in_progress" to="done" reason=""
- 2026-12-04T14:24:58Z B2 done_gate accepted="BUILD, C1, C2, C3, C4, C5"
- 2026-12-04T14:25:05Z B3 accept reason="" invalidated="" brief="/tmp/claude-1000/s/305896541635/scratchpad/b3-brief.md"
- 2026-12-04T14:25:05Z B3 check_start check="C1" run="b59cdd9736de81dc410cd8cbfe6270d1"
- 2026-12-04T14:25:06Z B3 check_finish check="C1" run="b59cdd9736de81dc410cd8cbfe6270d1" result="pass" executor="tool" reason=""
- 2026-12-04T14:25:12Z B3 check_start check="R1" run="2f37605057f79e41e51bf42c97ce0a49"
- 2026-12-04T14:25:12Z B3 check_finish check="R1" run="2f37605057f79e41e51bf42c97ce0a49" result="pass" executor="attested" reason="TaskCompleted blocked G1 with 'G1: BUILD: no result recorded'"
- 2026-12-04T14:25:12Z B3 status from="pending" to="done" reason=""
- 2026-12-04T14:25:12Z B3 done_gate accepted="C1, R1"
- 2026-12-04T14:31:50Z B4 accept reason="" invalidated=""
- 2026-12-04T14:31:55Z B4 check_start check="C1" run="9b1337afe8e3cf43a18a5c5f6ba8b0ee"
- 2026-12-04T14:31:58Z B4 check_finish check="C1" run="9b1337afe8e3cf43a18a5c5f6ba8b0ee" result="pass" executor="tool" reason=""
- 2026-12-04T14:31:58Z B4 check_start check="C2" run="9e3b7b6629fe06ab53b0476c85385cb8"
- 2026-12-04T14:31:58Z B4 check_finish check="C2" run="9e3b7b6629fe06ab53b0476c85385cb8" result="pass" executor="tool" reason=""
- 2026-12-04T14:32:06Z B4 check_start check="R1" run="28b4a73a304fc6ecc545616ca854208e"
- 2026-12-04T14:32:06Z B4 check_finish check="R1" run="28b4a73a304fc6ecc545616ca854208e" result="pass" executor="attested" reason="8766 process runs from releases/3.120.0-09f3501e1573 and answers HTTP"
- 2026-12-04T14:32:06Z B4 status from="pending" to="done" reason="released 3.120.0, env enabled, dashboard restarted"
- 2026-12-04T14:32:06Z B4 done_gate accepted="C1, C2, R1"
<!-- fsa:log:end -->

<!-- fsa:blockers:start -->
```json
{
  "blockers": {
    "B1": {
      "created_at": "2026-12-04T14:04:48.859880Z",
      "kind": "worker",
      "next": "audit U2, run suites, live check",
      "resolution": {
        "at": "2026-12-04T14:14:25.742285Z",
        "by": "tool",
        "evidence": "",
        "reason": "worker run finished and audited; lead resumes the rows"
      },
      "resumes": {
        "B1": "verifying",
        "B3": "pending",
        "B4": "pending"
      },
      "rows": [
        "B1",
        "B3",
        "B4"
      ],
      "status": "withdrawn",
      "text": "Codex U2 run (stop-guard/dashboard/TaskList) in progress",
      "why": "audit, full suite and live check need U2 landed"
    },
    "B2": {
      "created_at": "2026-12-04T14:06:20.473274Z",
      "kind": "worker",
      "next": "scope_violation: see run implement-20261204-140413-2827291",
      "resolution": {
        "at": "2026-12-04T14:14:25.855418Z",
        "by": "tool",
        "evidence": "",
        "reason": "worker run finished and audited; lead resumes the rows"
      },
      "resumes": {
        "B2": "in_progress"
      },
      "rows": [
        "B2"
      ],
      "status": "withdrawn",
      "text": "implement-20261204-140413-2827291",
      "why": ""
    }
  },
  "schema": 1
}
```
<!-- fsa:blockers:end -->

<!-- fsa:evidence:start -->
```json
{
  "baselines": {},
  "deliverables": {
    "B1": {
      "automated_waiver": null,
      "checks": {
        "BUILD": {
          "command": "python3 -m py_compile plugins/fullstack-agents/scripts/lib/task_mirror.py",
          "cwd": ".",
          "definition_digest": "2c896ce91eb037a7f897b94e69b2760ff44b9797d958aa450f77535dd343317f",
          "expect": {
            "none": "compile/lint success is silent"
          },
          "method": "command"
        },
        "C1": {
          "command": "python3 -m unittest tests.dashboard.test_task_mirror",
          "cwd": ".",
          "definition_digest": "a10156d5a28e41e61ab011336d05480c3e98131937022e2ec30f080e6479c0ed",
          "expect": {
            "patterns": [
              "OK"
            ],
            "reject": []
          },
          "method": "command"
        },
        "C2": {
          "command": "python3 -m unittest tests.dashboard.test_task_mirror",
          "cwd": ".",
          "definition_digest": "f7ecc483d796cda968d6cff70a823fce743740ee8f4c9921e9ebcbd911d314eb",
          "expect": {
            "patterns": [
              "OK"
            ],
            "reject": []
          },
          "method": "command"
        },
        "C3": {
          "command": "python3 -m unittest tests.dashboard.test_task_mirror",
          "cwd": ".",
          "definition_digest": "f7fb0eff9cfaad4009dfd5b17e31ce389daaa49cb4bfce75c3554121eab1158a",
          "expect": {
            "patterns": [
              "OK"
            ],
            "reject": []
          },
          "method": "command"
        },
        "C4": {
          "command": "python3 -m unittest tests.dashboard.test_task_mirror",
          "cwd": ".",
          "definition_digest": "369ffbdec42f3fcd1d0568014d4240f900ad851653d68fec06ff42c258da7c90",
          "expect": {
            "patterns": [
              "OK"
            ],
            "reject": []
          },
          "method": "command"
        },
        "C5": {
          "command": "python3 -m unittest tests.dashboard.test_task_mirror",
          "cwd": ".",
          "definition_digest": "6d2727bf228bd37decf13f0cc6e77c82402e65aa591332369908eb6ebb746a59",
          "expect": {
            "patterns": [
              "OK"
            ],
            "reject": []
          },
          "method": "command"
        },
        "C6": {
          "command": "python3 -m unittest discover -s tests/dashboard",
          "cwd": ".",
          "definition_digest": "e732b1caf26a3134b94970598dba95621f4fbfca5bf323618d863bb3bc75272c",
          "expect": {
            "patterns": [
              "OK"
            ],
            "reject": []
          },
          "method": "command"
        }
      },
      "completed": {
        "at": "2026-12-04T14:24:58.713780Z",
        "with": {
          "BUILD": "pass",
          "C1": "pass",
          "C2": "pass",
          "C3": "pass",
          "C4": "pass",
          "C5": "pass",
          "C6": "pass"
        }
      },
      "criteria": [
        {
          "checks": [
            "C1"
          ],
          "id": "1",
          "text": "record: create/update(status, subject, deleted, addBlockedBy)/list round-trip through load; failed or malformed results change nothing; `updated` unchanged when a list repeats the stored set"
        },
        {
          "checks": [
            "C2"
          ],
          "id": "2",
          "text": "as_ledger: format \"builtin\", completed->done, counts/total/completed, no \"file\"; {} for unknown session"
        },
        {
          "checks": [
            "C3"
          ],
          "id": "3",
          "text": "/clear: session_end(reason clear) then session_start(source clear) with one mocked identity copies the mirror to the new id once; other reasons, missing identity, missing mirror and records over 300 s do nothing; nothing on stdout"
        },
        {
          "checks": [
            "C4"
          ],
          "id": "4",
          "text": "completed: exit 2 + blocking lines on stderr for \"<ROW>: ...\" when ROW has a recorded spec whose report is not ok; exit 0 for rows without a spec, steps, unrelated subjects, unbound sessions, legacy ledgers and internal errors"
        },
        {
          "checks": [
            "C5"
          ],
          "id": "5",
          "text": "CLI `python3 -I task_mirror.py record|session-end|session-start|completed` reads stdin JSON; invalid JSON exits 0"
        },
        {
          "checks": [
            "C6"
          ],
          "id": "6",
          "text": "No regressions"
        },
        {
          "checks": [
            "BUILD"
          ],
          "id": "BUILD",
          "text": "BUILD passes"
        }
      ],
      "kind": "code",
      "results": {
        "BUILD": {
          "definition_digest": "2c896ce91eb037a7f897b94e69b2760ff44b9797d958aa450f77535dd343317f",
          "evidence": [
            {
              "path": "/tmp/claude-1000/s/305896541635/scratchpad/checks/B1-BUILD.log",
              "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
            }
          ],
          "executor": "tool",
          "exit": 0,
          "finished_at": "2026-12-04T14:19:24.861974Z",
          "reason": null,
          "result": "pass",
          "started_at": "2026-12-04T14:19:24.781975Z",
          "state_after": {
            "digest": "040085e17e76a4d353c4df4ad6cd7618702b1804ab664c1c7c19107ca886dbf4",
            "files": 6,
            "head": "899bc205478191f1f63d1b76e59712c15c6b0cd2"
          },
          "state_before": {
            "digest": "040085e17e76a4d353c4df4ad6cd7618702b1804ab664c1c7c19107ca886dbf4",
            "files": 6,
            "head": "899bc205478191f1f63d1b76e59712c15c6b0cd2"
          }
        },
        "C1": {
          "definition_digest": "a10156d5a28e41e61ab011336d05480c3e98131937022e2ec30f080e6479c0ed",
          "evidence": [
            {
              "path": "/tmp/claude-1000/s/305896541635/scratchpad/checks/B1-C1.log",
              "sha256": "67f8127be956aae71a639e2534e85f925c30c7e6a5eeeab91e2121dd27565d43"
            }
          ],
          "executor": "tool",
          "exit": 0,
          "finished_at": "2026-12-04T14:19:25.669924Z",
          "reason": null,
          "result": "pass",
          "started_at": "2026-12-04T14:19:24.939152Z",
          "state_after": {
            "digest": "040085e17e76a4d353c4df4ad6cd7618702b1804ab664c1c7c19107ca886dbf4",
            "files": 6,
            "head": "899bc205478191f1f63d1b76e59712c15c6b0cd2"
          },
          "state_before": {
            "digest": "040085e17e76a4d353c4df4ad6cd7618702b1804ab664c1c7c19107ca886dbf4",
            "files": 6,
            "head": "899bc205478191f1f63d1b76e59712c15c6b0cd2"
          }
        },
        "C2": {
          "definition_digest": "f7ecc483d796cda968d6cff70a823fce743740ee8f4c9921e9ebcbd911d314eb",
          "evidence": [
            {
              "path": "/tmp/claude-1000/s/305896541635/scratchpad/checks/B1-C2.log",
              "sha256": "7a201f79f0ef05c21002b23a7fdcd4dda8eb51d95216221cda7598e5699eb883"
            }
          ],
          "executor": "tool",
          "exit": 0,
          "finished_at": "2026-12-04T14:19:26.537823Z",
          "reason": null,
          "result": "pass",
          "started_at": "2026-12-04T14:19:25.755628Z",
          "state_after": {
            "digest": "040085e17e76a4d353c4df4ad6cd7618702b1804ab664c1c7c19107ca886dbf4",
            "files": 6,
            "head": "899bc205478191f1f63d1b76e59712c15c6b0cd2"
          },
          "state_before": {
            "digest": "040085e17e76a4d353c4df4ad6cd7618702b1804ab664c1c7c19107ca886dbf4",
            "files": 6,
            "head": "899bc205478191f1f63d1b76e59712c15c6b0cd2"
          }
        },
        "C3": {
          "definition_digest": "f7fb0eff9cfaad4009dfd5b17e31ce389daaa49cb4bfce75c3554121eab1158a",
          "evidence": [
            {
              "path": "/tmp/claude-1000/s/305896541635/scratchpad/checks/B1-C3.log",
              "sha256": "67f8127be956aae71a639e2534e85f925c30c7e6a5eeeab91e2121dd27565d43"
            }
          ],
          "executor": "tool",
          "exit": 0,
          "finished_at": "2026-12-04T14:19:27.346943Z",
          "reason": null,
          "result": "pass",
          "started_at": "2026-12-04T14:19:26.616376Z",
          "state_after": {
            "digest": "040085e17e76a4d353c4df4ad6cd7618702b1804ab664c1c7c19107ca886dbf4",
            "files": 6,
            "head": "899bc205478191f1f63d1b76e59712c15c6b0cd2"
          },
          "state_before": {
            "digest": "040085e17e76a4d353c4df4ad6cd7618702b1804ab664c1c7c19107ca886dbf4",
            "files": 6,
            "head": "899bc205478191f1f63d1b76e59712c15c6b0cd2"
          }
        },
        "C4": {
          "definition_digest": "369ffbdec42f3fcd1d0568014d4240f900ad851653d68fec06ff42c258da7c90",
          "evidence": [
            {
              "path": "/tmp/claude-1000/s/305896541635/scratchpad/checks/B1-C4.log",
              "sha256": "403dcfd13b62f69870a97caca97eff73c768b98ffd24c7e01fe463c927021407"
            }
          ],
          "executor": "tool",
          "exit": 0,
          "finished_at": "2026-12-04T14:19:28.155010Z",
          "reason": null,
          "result": "pass",
          "started_at": "2026-12-04T14:19:27.424011Z",
          "state_after": {
            "digest": "040085e17e76a4d353c4df4ad6cd7618702b1804ab664c1c7c19107ca886dbf4",
            "files": 6,
            "head": "899bc205478191f1f63d1b76e59712c15c6b0cd2"
          },
          "state_before": {
            "digest": "040085e17e76a4d353c4df4ad6cd7618702b1804ab664c1c7c19107ca886dbf4",
            "files": 6,
            "head": "899bc205478191f1f63d1b76e59712c15c6b0cd2"
          }
        },
        "C5": {
          "definition_digest": "6d2727bf228bd37decf13f0cc6e77c82402e65aa591332369908eb6ebb746a59",
          "evidence": [
            {
              "path": "/tmp/claude-1000/s/305896541635/scratchpad/checks/B1-C5.log",
              "sha256": "c2bd83e1177bf0f9c8a59eb9010aedfa8502eff39d210bf11edb2b044fdde593"
            }
          ],
          "executor": "tool",
          "exit": 0,
          "finished_at": "2026-12-04T14:19:28.917622Z",
          "reason": null,
          "result": "pass",
          "started_at": "2026-12-04T14:19:28.236447Z",
          "state_after": {
            "digest": "040085e17e76a4d353c4df4ad6cd7618702b1804ab664c1c7c19107ca886dbf4",
            "files": 6,
            "head": "899bc205478191f1f63d1b76e59712c15c6b0cd2"
          },
          "state_before": {
            "digest": "040085e17e76a4d353c4df4ad6cd7618702b1804ab664c1c7c19107ca886dbf4",
            "files": 6,
            "head": "899bc205478191f1f63d1b76e59712c15c6b0cd2"
          }
        },
        "C6": {
          "definition_digest": "e732b1caf26a3134b94970598dba95621f4fbfca5bf323618d863bb3bc75272c",
          "evidence": [
            {
              "path": "/tmp/claude-1000/s/305896541635/scratchpad/checks/B1-C6.log",
              "sha256": "bde8101ddad4e02c4b769857771551a4bde9c54aeeac49c070ed8f9fd55b3b74"
            }
          ],
          "executor": "tool",
          "exit": 0,
          "finished_at": "2026-12-04T14:22:57.429195Z",
          "reason": null,
          "result": "pass",
          "started_at": "2026-12-04T14:21:59.116276Z",
          "state_after": {
            "digest": "040085e17e76a4d353c4df4ad6cd7618702b1804ab664c1c7c19107ca886dbf4",
            "files": 6,
            "head": "899bc205478191f1f63d1b76e59712c15c6b0cd2"
          },
          "state_before": {
            "digest": "040085e17e76a4d353c4df4ad6cd7618702b1804ab664c1c7c19107ca886dbf4",
            "files": 6,
            "head": "899bc205478191f1f63d1b76e59712c15c6b0cd2"
          }
        }
      },
      "scope": {
        "dependencies": [
          "plugins/fullstack-agents/scripts/lib/task_evidence.py",
          "plugins/fullstack-agents/scripts/lib/task_lifecycle.py",
          "plugins/fullstack-agents/scripts/lib/task_rules.py",
          "plugins/fullstack-agents/scripts/lib/task_tracking.py"
        ],
        "dependencies_none": null,
        "env": [],
        "inputs": [],
        "paths": [
          "SITES (reuse, never copy): task_tracking._state_dir (lib/task_tracking.py:36), _atomic (:228), SID (:32); task_lifecycle._own_identity (lib/task_lifecycle.py:40), _bound_ledger (:225), _prune_parked (:116, pattern for handoff pruning); task_evidence.cmd_verify steps (lib/task_evidence.py:744-755), load_block, build_report (:701); task_rules status names (pending, in_progress, done).",
          "plugins/fullstack-agents/scripts/lib/task_mirror.py",
          "tests/dashboard/test_task_mirror.py"
        ],
        "rationale": "new module and its tests; checks import the task libs it reuses"
      },
      "spec_at": "2026-12-04T14:21:53.614102Z"
    },
    "B2": {
      "automated_waiver": null,
      "checks": {
        "BUILD": {
          "command": "python3 -m py_compile plugins/fullstack-agents/scripts/lib/stop_guard.py",
          "cwd": ".",
          "definition_digest": "ba913eb899f70e10900a01079f10fd5d4e26ce44982743a060082e0aaf790184",
          "expect": {
            "none": "compile/lint success is silent"
          },
          "method": "command"
        },
        "C1": {
          "command": "python3 -m unittest discover -s tests/codex",
          "cwd": ".",
          "definition_digest": "7b1002050470c951b3ccce86864569b0e8a07f8ff38a2aa53c8230b027f40775",
          "expect": {
            "patterns": [
              "OK"
            ],
            "reject": []
          },
          "method": "command"
        },
        "C2": {
          "command": "python3 -m unittest tests.dashboard.test_control_regressions",
          "cwd": ".",
          "definition_digest": "e2deb9eb5516bb0a67c7ff7b6e91a2dabd23e23d3a6ad0cd24e6d6e4df4f4c01",
          "expect": {
            "patterns": [
              "OK"
            ],
            "reject": []
          },
          "method": "command"
        },
        "C3": {
          "command": "python3 -m unittest discover -s tests/dashboard",
          "cwd": ".",
          "definition_digest": "275c7d450bfc7c457351a1a0fda841e63bd6c196034edc6560350deffe78310d",
          "expect": {
            "patterns": [
              "OK"
            ],
            "reject": []
          },
          "method": "command"
        },
        "C4": {
          "command": "npm run build",
          "cwd": "dashboard",
          "definition_digest": "fbb18c22f5b8dab2451e2d7bad182a7438a7cbb7b3883dc15c09e53f8c5e3861",
          "expect": {
            "patterns": [
              "built in"
            ],
            "reject": []
          },
          "method": "command"
        },
        "C5": {
          "command": "python3 -m unittest discover -s tests/dashboard",
          "cwd": ".",
          "definition_digest": "451fa1b546aea4cb17a1788a06cbe8236339b1cc6d83ed42da2ebe9de0fc13a3",
          "expect": {
            "patterns": [
              "OK"
            ],
            "reject": []
          },
          "method": "command"
        }
      },
      "completed": {
        "at": "2026-12-04T14:24:58.796093Z",
        "with": {
          "BUILD": "pass",
          "C1": "pass",
          "C2": "pass",
          "C3": "pass",
          "C4": "pass",
          "C5": "pass"
        }
      },
      "criteria": [
        {
          "checks": [
            "C1"
          ],
          "id": "1",
          "text": "Codex bundle stop-guard works again"
        },
        {
          "checks": [
            "C2"
          ],
          "id": "2",
          "text": "Claude sessions still fall back to the mirror; codex engine does not"
        },
        {
          "checks": [
            "C3"
          ],
          "id": "3",
          "text": "No regressions"
        },
        {
          "checks": [
            "C4"
          ],
          "id": "4",
          "text": "Bundle rebuilt from source"
        },
        {
          "checks": [
            "C5"
          ],
          "id": "5",
          "text": "No regressions"
        },
        {
          "checks": [
            "BUILD"
          ],
          "id": "BUILD",
          "text": "BUILD passes"
        }
      ],
      "kind": "code",
      "results": {
        "BUILD": {
          "definition_digest": "ba913eb899f70e10900a01079f10fd5d4e26ce44982743a060082e0aaf790184",
          "evidence": [
            {
              "path": "/tmp/claude-1000/s/305896541635/scratchpad/checks/B2-BUILD.log",
              "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
            }
          ],
          "executor": "tool",
          "exit": 0,
          "finished_at": "2026-12-04T14:19:29.283561Z",
          "reason": null,
          "result": "pass",
          "started_at": "2026-12-04T14:19:29.200267Z",
          "state_after": {
            "digest": "39d1b99200b89abe76e95c85ea9daff447ec5c644d5253d44120e25b07aa32f7",
            "files": 13,
            "head": "899bc205478191f1f63d1b76e59712c15c6b0cd2"
          },
          "state_before": {
            "digest": "39d1b99200b89abe76e95c85ea9daff447ec5c644d5253d44120e25b07aa32f7",
            "files": 13,
            "head": "899bc205478191f1f63d1b76e59712c15c6b0cd2"
          }
        },
        "C1": {
          "definition_digest": "7b1002050470c951b3ccce86864569b0e8a07f8ff38a2aa53c8230b027f40775",
          "evidence": [
            {
              "path": "/tmp/claude-1000/s/305896541635/scratchpad/checks/B2-C1.log",
              "sha256": "f297ebd2ffb2b3060416bf3c3066a3ae0d8a1426c69038752ff3a54e4982ea22"
            }
          ],
          "executor": "tool",
          "exit": 0,
          "finished_at": "2026-12-04T14:21:30.399395Z",
          "reason": null,
          "result": "pass",
          "started_at": "2026-12-04T14:19:29.364302Z",
          "state_after": {
            "digest": "39d1b99200b89abe76e95c85ea9daff447ec5c644d5253d44120e25b07aa32f7",
            "files": 13,
            "head": "899bc205478191f1f63d1b76e59712c15c6b0cd2"
          },
          "state_before": {
            "digest": "39d1b99200b89abe76e95c85ea9daff447ec5c644d5253d44120e25b07aa32f7",
            "files": 13,
            "head": "899bc205478191f1f63d1b76e59712c15c6b0cd2"
          }
        },
        "C2": {
          "definition_digest": "e2deb9eb5516bb0a67c7ff7b6e91a2dabd23e23d3a6ad0cd24e6d6e4df4f4c01",
          "evidence": [
            {
              "path": "/tmp/claude-1000/s/305896541635/scratchpad/checks/B2-C2.log",
              "sha256": "5c27b53fdeee5e11bac54ca3f5b0da24ba6da9b547c1eeab88fa787845b733e6"
            }
          ],
          "executor": "tool",
          "exit": 0,
          "finished_at": "2026-12-04T14:21:31.653627Z",
          "reason": null,
          "result": "pass",
          "started_at": "2026-12-04T14:21:30.517187Z",
          "state_after": {
            "digest": "39d1b99200b89abe76e95c85ea9daff447ec5c644d5253d44120e25b07aa32f7",
            "files": 13,
            "head": "899bc205478191f1f63d1b76e59712c15c6b0cd2"
          },
          "state_before": {
            "digest": "39d1b99200b89abe76e95c85ea9daff447ec5c644d5253d44120e25b07aa32f7",
            "files": 13,
            "head": "899bc205478191f1f63d1b76e59712c15c6b0cd2"
          }
        },
        "C3": {
          "definition_digest": "275c7d450bfc7c457351a1a0fda841e63bd6c196034edc6560350deffe78310d",
          "evidence": [
            {
              "path": "/tmp/claude-1000/s/305896541635/scratchpad/checks/B2-C3.log",
              "sha256": "2908c121ccd0b24f3f9a3df0b4c7c015ac3e57a98f8366811f20638476675566"
            }
          ],
          "executor": "tool",
          "exit": 0,
          "finished_at": "2026-12-04T14:23:55.788641Z",
          "reason": null,
          "result": "pass",
          "started_at": "2026-12-04T14:22:57.522526Z",
          "state_after": {
            "digest": "39d1b99200b89abe76e95c85ea9daff447ec5c644d5253d44120e25b07aa32f7",
            "files": 13,
            "head": "899bc205478191f1f63d1b76e59712c15c6b0cd2"
          },
          "state_before": {
            "digest": "39d1b99200b89abe76e95c85ea9daff447ec5c644d5253d44120e25b07aa32f7",
            "files": 13,
            "head": "899bc205478191f1f63d1b76e59712c15c6b0cd2"
          }
        },
        "C4": {
          "definition_digest": "fbb18c22f5b8dab2451e2d7bad182a7438a7cbb7b3883dc15c09e53f8c5e3861",
          "evidence": [
            {
              "path": "/tmp/claude-1000/s/305896541635/scratchpad/checks/B2-C4.log",
              "sha256": "b81dc3546bb0eebce8932999cc7f40bb89bdf89cddc6d54f49a0155682085801"
            }
          ],
          "executor": "tool",
          "exit": 0,
          "finished_at": "2026-12-04T14:21:41.057095Z",
          "reason": null,
          "result": "pass",
          "started_at": "2026-12-04T14:21:31.953064Z",
          "state_after": {
            "digest": "39d1b99200b89abe76e95c85ea9daff447ec5c644d5253d44120e25b07aa32f7",
            "files": 13,
            "head": "899bc205478191f1f63d1b76e59712c15c6b0cd2"
          },
          "state_before": {
            "digest": "39d1b99200b89abe76e95c85ea9daff447ec5c644d5253d44120e25b07aa32f7",
            "files": 13,
            "head": "899bc205478191f1f63d1b76e59712c15c6b0cd2"
          }
        },
        "C5": {
          "definition_digest": "451fa1b546aea4cb17a1788a06cbe8236339b1cc6d83ed42da2ebe9de0fc13a3",
          "evidence": [
            {
              "path": "/tmp/claude-1000/s/305896541635/scratchpad/checks/B2-C5.log",
              "sha256": "5aa6cdb001d29f8e201254f4e0a40a80f2b150945038b6ec15e194bac04b317d"
            }
          ],
          "executor": "tool",
          "exit": 0,
          "finished_at": "2026-12-04T14:24:53.254966Z",
          "reason": null,
          "result": "pass",
          "started_at": "2026-12-04T14:23:55.868365Z",
          "state_after": {
            "digest": "39d1b99200b89abe76e95c85ea9daff447ec5c644d5253d44120e25b07aa32f7",
            "files": 13,
            "head": "899bc205478191f1f63d1b76e59712c15c6b0cd2"
          },
          "state_before": {
            "digest": "39d1b99200b89abe76e95c85ea9daff447ec5c644d5253d44120e25b07aa32f7",
            "files": 13,
            "head": "899bc205478191f1f63d1b76e59712c15c6b0cd2"
          }
        }
      },
      "scope": {
        "dependencies": [
          "integrations/codex/scripts/build.py",
          "plugins/fullstack-agents/scripts/lib/task_mirror.py",
          "plugins/fullstack-agents/scripts/lib/task_rules.py",
          "plugins/fullstack-agents/scripts/lib/task_tracking.py"
        ],
        "dependencies_none": null,
        "env": [],
        "inputs": [],
        "paths": [
          "dashboard/src/panel/TaskList.test.ts",
          "dashboard/src/panel/TaskList.tsx",
          "plugins/fullstack-agents/scripts/fsa-dashboard",
          "plugins/fullstack-agents/scripts/lib/dashboard-react/app.css",
          "plugins/fullstack-agents/scripts/lib/dashboard-react/app.js",
          "plugins/fullstack-agents/scripts/lib/stop_guard.py",
          "tests/codex/test_integration.py",
          "tests/dashboard/test_control_regressions.py",
          "tests/dashboard/test_herdr_sessions.py"
        ],
        "rationale": "stop-guard is shared with the Codex bundle built by build.py; its tests cover both engines"
      },
      "spec_at": "2026-12-04T14:21:53.768977Z"
    },
    "B3": {
      "automated_waiver": null,
      "checks": {
        "C1": {
          "command": "python3 -m unittest tests.dashboard.test_task_mirror",
          "cwd": ".",
          "definition_digest": "54dd3d14d61b1b0fc1d396294a585ebbba96a5388887be9cec5ac8624259bbf9",
          "expect": {
            "patterns": [
              "OK"
            ],
            "reject": []
          },
          "method": "command"
        },
        "R1": {
          "definition_digest": "3671da14aafa0d2e289cb6daf5a29b2e9ae708d69d9af110aa6bc1027e5eefa8",
          "method": "inspection"
        }
      },
      "completed": {
        "at": "2026-12-04T14:25:12.492401Z",
        "with": {
          "C1": "pass",
          "R1": "pass"
        }
      },
      "criteria": [
        {
          "checks": [
            "C1"
          ],
          "id": "1",
          "text": "completed() blocks spec rows whose report fails, passes the rest"
        },
        {
          "checks": [
            "R1"
          ],
          "id": "2",
          "text": "Live interactive session blocked 'G1: gated' with its BUILD/C1 lines"
        }
      ],
      "kind": "code",
      "results": {
        "C1": {
          "definition_digest": "54dd3d14d61b1b0fc1d396294a585ebbba96a5388887be9cec5ac8624259bbf9",
          "evidence": [
            {
              "path": "/tmp/claude-1000/s/305896541635/scratchpad/checks/B3-C1.log",
              "sha256": "4ca0eb79889adeefe7bdcc100877adc9b9dbf54475d87059a587871746fb22d0"
            }
          ],
          "executor": "tool",
          "exit": 0,
          "finished_at": "2026-12-04T14:25:06.408153Z",
          "reason": null,
          "result": "pass",
          "started_at": "2026-12-04T14:25:05.823893Z",
          "state_after": {
            "digest": "df1b4acca9397ebb5e498eefe9bdb7d06974f165380de9f9cbad1b05e7dd29c6",
            "files": 5,
            "head": "899bc205478191f1f63d1b76e59712c15c6b0cd2"
          },
          "state_before": {
            "digest": "df1b4acca9397ebb5e498eefe9bdb7d06974f165380de9f9cbad1b05e7dd29c6",
            "files": 5,
            "head": "899bc205478191f1f63d1b76e59712c15c6b0cd2"
          }
        },
        "R1": {
          "definition_digest": "3671da14aafa0d2e289cb6daf5a29b2e9ae708d69d9af110aa6bc1027e5eefa8",
          "evidence": [
            {
              "path": "/home/adel/.claude/projects/-tmp-claude-1000-s-305896541635-scratchpad-live-repo/22222222-0000-4000-8000-000000000001.jsonl",
              "sha256": "ef65bf134b31df8509eb93f26b64217d18f365ea526ff3f3725bda3224b5b64f"
            }
          ],
          "executor": "attested",
          "finished_at": "2026-12-04T14:25:12.418839Z",
          "reason": "TaskCompleted blocked G1 with 'G1: BUILD: no result recorded'",
          "result": "pass",
          "started_at": "2026-12-04T14:25:12.341534Z",
          "state_after": {
            "digest": "df1b4acca9397ebb5e498eefe9bdb7d06974f165380de9f9cbad1b05e7dd29c6",
            "files": 5,
            "head": "899bc205478191f1f63d1b76e59712c15c6b0cd2"
          },
          "state_before": {
            "digest": "df1b4acca9397ebb5e498eefe9bdb7d06974f165380de9f9cbad1b05e7dd29c6",
            "files": 5,
            "head": "899bc205478191f1f63d1b76e59712c15c6b0cd2"
          }
        }
      },
      "scope": {
        "dependencies": [
          "plugins/fullstack-agents/scripts/lib/task_evidence.py"
        ],
        "dependencies_none": null,
        "env": [],
        "inputs": [],
        "paths": [
          "plugins/fullstack-agents/hooks/hooks.json",
          "plugins/fullstack-agents/hooks/task-mirror",
          "plugins/fullstack-agents/scripts/lib/task_mirror.py",
          "tests/dashboard/test_task_mirror.py"
        ],
        "rationale": "gate module, its hook wrapper and wiring"
      },
      "spec_at": "2026-12-04T14:25:05.758198Z"
    },
    "B4": {
      "automated_waiver": null,
      "checks": {
        "C1": {
          "command": "git fetch -q origin && git merge-base --is-ancestor 09f3501 origin/main && grep -c '\"3.120.0\"' .claude-plugin/marketplace.json && test -d /home/adel/.local/share/fullstack-agents/releases/3.120.0-09f3501e1573 && echo RELEASED",
          "cwd": ".",
          "definition_digest": "1cf9883b3a89519a884ffd8d27e2012b9a4f4adcb81467e8b6152ecbd9e563f0",
          "expect": {
            "patterns": [
              "RELEASED"
            ],
            "reject": []
          },
          "method": "command"
        },
        "C2": {
          "command": "python3 -c \"import json,os;print('ENV', json.load(open(os.path.expanduser('~/.claude/settings.json')))['env']['CLAUDE_CODE_ENABLE_TODO_TOOLS'])\"",
          "cwd": ".",
          "definition_digest": "b005fabe9d3a659bb12ba894c93e7a7945662382bce87c794dde1f82c5d862d4",
          "expect": {
            "patterns": [
              "ENV 1"
            ],
            "reject": []
          },
          "method": "command"
        },
        "R1": {
          "definition_digest": "0b33454f15aeff290c457e1cd3dac55aa48df2c6f51646b30631c6f188530f77",
          "method": "inspection"
        }
      },
      "completed": {
        "at": "2026-12-04T14:32:06.178910Z",
        "with": {
          "C1": "pass",
          "C2": "pass",
          "R1": "pass"
        }
      },
      "criteria": [
        {
          "checks": [
            "C1"
          ],
          "id": "1",
          "text": "3.120.0 released on main and pushed; release exported"
        },
        {
          "checks": [
            "C2"
          ],
          "id": "2",
          "text": "CLAUDE_CODE_ENABLE_TODO_TOOLS=1 in ~/.claude/settings.json env"
        },
        {
          "checks": [
            "R1"
          ],
          "id": "3",
          "text": "dashboard 8766 runs the 3.120.0 release"
        }
      ],
      "kind": "other",
      "results": {
        "C1": {
          "definition_digest": "1cf9883b3a89519a884ffd8d27e2012b9a4f4adcb81467e8b6152ecbd9e563f0",
          "evidence": [
            {
              "path": "/tmp/claude-1000/s/228874501779/scratchpad/B4-C1.log",
              "sha256": "8aabf2876f82f709589c168da79ae62a561fffe41643a36c23f76d0bd540a6ef"
            }
          ],
          "executor": "tool",
          "exit": 0,
          "finished_at": "2026-12-04T14:31:58.538087Z",
          "reason": null,
          "result": "pass",
          "started_at": "2026-12-04T14:31:55.427577Z",
          "state_after": {
            "digest": "577160fd97fabc3bef7083a6ecb5716be0a971011d914dd10e45b9718ec95b35",
            "files": 3,
            "head": "09f3501e1573dcf80f8d60f684a0c159a825a7f9"
          },
          "state_before": {
            "digest": "577160fd97fabc3bef7083a6ecb5716be0a971011d914dd10e45b9718ec95b35",
            "files": 3,
            "head": "09f3501e1573dcf80f8d60f684a0c159a825a7f9"
          }
        },
        "C2": {
          "definition_digest": "b005fabe9d3a659bb12ba894c93e7a7945662382bce87c794dde1f82c5d862d4",
          "evidence": [
            {
              "path": "/tmp/claude-1000/s/228874501779/scratchpad/B4-C2.log",
              "sha256": "a679cdaa8b59f0f78ef6734be0700a86af94d8866786bda77a022887d442a635"
            }
          ],
          "executor": "tool",
          "exit": 0,
          "finished_at": "2026-12-04T14:31:58.737329Z",
          "reason": null,
          "result": "pass",
          "started_at": "2026-12-04T14:31:58.646603Z",
          "state_after": {
            "digest": "577160fd97fabc3bef7083a6ecb5716be0a971011d914dd10e45b9718ec95b35",
            "files": 3,
            "head": "09f3501e1573dcf80f8d60f684a0c159a825a7f9"
          },
          "state_before": {
            "digest": "577160fd97fabc3bef7083a6ecb5716be0a971011d914dd10e45b9718ec95b35",
            "files": 3,
            "head": "09f3501e1573dcf80f8d60f684a0c159a825a7f9"
          }
        },
        "R1": {
          "definition_digest": "0b33454f15aeff290c457e1cd3dac55aa48df2c6f51646b30631c6f188530f77",
          "evidence": [
            {
              "path": "/tmp/claude-1000/s/228874501779/scratchpad/B4-R1.txt",
              "sha256": "b6749266728964b71774a148931bdc2a61bb7e2d26a56b6dbdcabdf4cfcc316f"
            }
          ],
          "executor": "attested",
          "finished_at": "2026-12-04T14:32:06.116548Z",
          "reason": "8766 process runs from releases/3.120.0-09f3501e1573 and answers HTTP",
          "result": "pass",
          "started_at": "2026-12-04T14:32:06.039832Z",
          "state_after": {
            "digest": "577160fd97fabc3bef7083a6ecb5716be0a971011d914dd10e45b9718ec95b35",
            "files": 3,
            "head": "09f3501e1573dcf80f8d60f684a0c159a825a7f9"
          },
          "state_before": {
            "digest": "577160fd97fabc3bef7083a6ecb5716be0a971011d914dd10e45b9718ec95b35",
            "files": 3,
            "head": "09f3501e1573dcf80f8d60f684a0c159a825a7f9"
          }
        }
      },
      "scope": {
        "dependencies": [],
        "dependencies_none": "version bump only",
        "env": [],
        "inputs": [],
        "paths": [
          ".claude-plugin/marketplace.json",
          "plugins/fullstack-agents/.claude-plugin/plugin.json",
          "plugins/fullstack-agents-codex/.codex-plugin/plugin.json"
        ],
        "rationale": "release metadata, user settings env, shared dashboard restart"
      },
      "spec_at": "2026-12-04T14:31:50.885505Z"
    }
  },
  "runs": {},
  "schema": 1
}
```
<!-- fsa:evidence:end -->

## Ownership log
- 2026-12-04T13:56:25.879571Z adopted by e617fe69-d359-4483-be86-199290b1222a from 8aff672f-03a4-401d-ae9b-bf6c149fa9d2 (free)
- 2026-12-04T14:26:06.454887Z adopted by 9faf1171-d5c9-4b99-b000-11ae1b9fc9f9 from e617fe69-d359-4483-be86-199290b1222a (free)
