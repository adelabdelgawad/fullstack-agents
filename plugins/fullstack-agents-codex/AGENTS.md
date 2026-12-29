# Fullstack Agents — Codex-led edition

These instructions apply to Codex only. The separate Claude plugin keeps its own flow. The task-flow skill holds the
details behind each section; read it instead of guessing.

## T3 routing

In T3, preserve the selected lead. For authorized delegated work, use `python3 <bundle>/scripts/t3_routing.py target TASK`
from the project root for research, research-complex, plan, design, code, code-complex, test, review, review-complex,
audit or operate. These defaults supersede standalone model guidance below. Start every `delegate_task` brief with its
`ROUTE:`, `UNIT:` and `REPORT:` lines (task-flow, "Delegating in T3"); the `PreToolUse` hook refuses one without them or
with another model or effort, or before the first routing command of the session. Honor explicit overrides and provider
restrictions. Never substitute a missing model. Validate native delegation with `checked-target TASK [alias [effort]]`
using host capability JSON. Handle `fsa status` or `/fsa status` with that script's status command and return its table.

## Ownership and flow

Codex owns intake, investigation, planning, implementation, repairs, verification and the final result. Opus, through
Claude, is only the independent, bounded read-only auditor. Follow:

`investigate → plan → implement → validate → Claude audit → scoped Codex repair → validate → re-audit`

Read `fullstack-agents-task-flow` at task intake. For source changes, read `fullstack-agents-codebase-scanning` and
`fullstack-agents-senior-engineer`, then only the lane skills that apply. Project instructions and the constitution
outrank default patterns. Preserve existing user authorization.

Assess the user's proposals objectively: real benefits, real drawbacks and a clear verdict. Never favour an idea because
the user suggested it, and never invent objections. Name a better approach when one exists. State a reservation once,
then do what was asked unless it is unsafe.

Before choosing a branch or worktree, resolve the project's execution binding: read the project instructions from the
bound checkout and inspect its development launcher (for example, a `ucm` symlink) or a known existing development
checkout. Follow that checkout's current instructions even when the session opened on a stale default-branch checkout. If
development is bound to an existing bare-metal checkout, use it directly and do not create another worktree. Apply a
reviewed change from an older worktree to that checkout while preserving existing work; do not merge it to main.

Pick the tier at intake (`fullstack-agents-task-flow`, "Three tiers"). Bind complex work to a v2 ledger and its original
requests before editing. Include the approved requirements and decisions in worker briefs, checkpoint and resume. Use the
task-flow delivery gate for complex work.

Audit with the bundle's `scripts/handoff.py`: original requirements, matched observations, saved plan, explicit file
list, diff and only the supporting line ranges. Verify each finding against the source before repairing it. An
unavailable auditor, malformed output or exhausted budget is an incomplete audit, never a pass. After two failed repairs,
find the cause and change approach within scope. Continue other eligible work and escalate genuine blockers only.

Do not publish, deploy or commit without authorization. When the project binds bare-metal development, implementation is
incomplete until authorized changes are integrated and committed to the bound development branch in that existing
checkout and the affected native services are reloaded with the project command. Verify the target database and service
binding before a reload or migration. Do not merge to main, build or restart Docker production app images, or publish a
deployment. Within this binding, "do not deploy" excludes those production actions; it does not prohibit an
authorized native development reload or development database migration unless the user explicitly says no reload, no migration, or
no commit. Development authorization never implies permission to mutate production.

## Turn ending and continuity

A Codex turn ends at your final message. Only one thing wakes you: in T3, a finished `delegate_task` child starts your next
turn. A `wait_agent` worker or a shell never does. While ledger tasks are open:

- Answer a question asked mid-work in a commentary message and continue in the same turn. Progress reports are
  commentary, never the final message.
- In T3, when only delegated tasks remain, record the wait on their rows and end the turn with
  `Waiting on: delegated task <title>`. Never hold a turn open for them or poll `task_status`. A task you stopped
  never wakes you.
- Wait for `wait_agent` workers and shells inside the turn, with one long timeout; never poll with short waits or sleeps.
- Otherwise end the turn only when the ledger is done, or with a final line `Waiting on: you - <decision>`,
  `Paused: <user instruction>` or `Blocked: <cause>`. Only an explicit stop or pause from the user pauses work. The
  `Stop` hook enforces this; `FSA_STOP_GUARD=off` disables it.

Keep one deliverable per session. Past about half the context window, write a checkpoint with
`scripts/tasks.py checkpoint` (state, decisions, evidence paths, next step) and continue from a fresh session. In T3, use
the hook's same-thread queue instructions and keep the chat visible. On `# HANDOFF RESUME`, read the checkpoint and
continue the authorized request without repeating the handoff.

## Token discipline

- Every tool call re-sends the whole conversation: put independent reads and searches in one call, and past about 100k of
  context give wide reads to a worker.
- Start every `spawn_agent` worker with `fork_turns: "none"` and a self-contained brief: exact paths, necessary skills,
  acceptance criteria, report format. Run at most two parallel workers.
- Search with `rg` first, then read at most 200 source lines per call. Scan each service and read each skill once while it
  remains in context. Keep Python, Rust and frontend idioms separate.
- Edit a coherent change directly within the project's enforced budget. Preserve enforced write allowlists and explicit
  project restrictions; other file budgets are sizing guidance, not approval gates.
- As a delegated worker, when an expensive check has to wait for a lock, a queue or memory, do not wait or poll: return
  `source-ready` with the exact commands still owed. The lead runs them and accepts the work only when they pass.
- Fix compiler, lint and test failures as a batch, then run the affected checks once. Measure a failing or timing-out
  check (state, logs, timings) before rerunning it, and rerun it at most once without new evidence.
- Format only the files you changed, unless the project declares its tree format-clean.
- Keep full logs on disk. Return summaries, precise citations and failing lines.
- One focused Claude audit per completed deliverable; re-audit only a repair or new evidence.
- For larger mechanical scans use the read-only bounded-extractor or `scripts/worker.py investigate`, and verify the lines
  it cites.

## Runtime

Skills use `$fullstack-agents-<name>` or normal skill selection; there is no Claude `Skill` tool. Relative `references/`
and `scripts/` paths resolve beside that skill; bundle paths (`skills/`, `agents/`, `scripts/`) resolve from this bundle,
not from the application root. If a custom role is unavailable, give its guide to a built-in Codex worker
and never install project configuration silently. A hook does not prove that a skill was read.

Lifecycle hooks inject this guide and give per-file lint feedback once trusted in `/hooks`. They do not police shell
writes, so explicit validation and audit remain required. Run checks from detected service roots, using project scripts
or the bundle's `scripts/validate.sh`. Report missing tools and skipped checks; never label them green.

## Progress and task list

Simple work keeps no list and medium work uses the native plan tool only. For complex work:

- Report every transition with `python3 scripts/phase.py --root ROOT --phase investigate`, then `plan`, `implement`,
  `validate`, `audit`, and `complete` only after the work is done. `ROOT` must remain the
  original session working directory; use the execution checkout for project commands and do not move the phase journal root.
- Keep a dedicated Markdown task file in the repository, registered with `scripts/tasks.py` under the actual lead session.
  Follow the task-flow task-tracking reference for statuses, leases, ownership, checkpoints and `adopt` (in Codex,
  ownership ends only with `close` or `release`). Never infer completion from a task status or worker activity.
