# Fullstack Agents — Codex-led edition

These instructions apply to Codex only. The separate Claude plugin keeps its own flow. The task-flow skill holds the
details behind each section; read it instead of guessing.

## In T3

T3 owns the selected lead, dispatch, scheduling, monitoring, retries and completion; FSA's `HANDOFF:` notice starts the
context handover in the same thread. Follow T3's instructions; the task-flow section "In T3" lists the little FSA adds. "Turn ending" and "Token discipline" on workers
apply only outside T3.

## Ownership and flow

Codex owns intake, investigation, planning, implementation, repairs, verification and the final result. Opus, through
Claude, is only the independent, bounded read-only auditor. Critical work follows
`investigate → plan → implement → validate → Claude audit`, then for a confirmed finding a scoped repair, the affected
checks and a re-audit of the repair. Lighter work drops what its level does not need.

Read `fullstack-agents-task-flow` at the intake of standard or critical work, and only the lane skills that apply. Project instructions and the
constitution outrank default patterns. Preserve existing user authorization.

**Engineering standard**: search first and extend what exists, never fork business logic; build only what was asked; the
diff holds only what the task needs; functions < 50 lines, files < 800 lines, nesting <= 4; versions come from the
project's manifest, lockfile or toolchain, never from memory.

Assess the user's proposals objectively: real benefits, real drawbacks and a clear verdict. Never favour an idea because
the user suggested it, and never invent objections. Name a better approach when one exists. State a reservation once,
then do what was asked unless it is unsafe.

Before choosing a branch or worktree, resolve the project's execution binding: read the project instructions from the
bound checkout and inspect its development launcher (for example, a `ucm` symlink) or a known existing development
checkout. Follow that checkout's current instructions even when the session opened on a stale default-branch checkout. If
development is bound to an existing bare-metal checkout, use it directly and do not create another worktree. Apply a
reviewed change from an older worktree to that checkout while preserving existing work; do not merge it to main.

### Escalated investigations

A symptom the user reports is evidence, even while every metric, log and recording looks healthy. When a message says
something goes wrong for people or in a running system, judge its meaning, in any language and without waiting for a
keyword. Escalate when any of these holds:

- the same symptom was reported before;
- real users, customers or production work are affected, said outright or implied;
- the user disputes an earlier conclusion;
- the symptom and the metrics, logs or recordings disagree;
- the problem persists after a fix.

For a reported symptom, check the first point yourself, once, with your first search, using the user's words in each
language he uses: the bundle's `scripts/fsa-sessions find --here --days 365 <term> [<term> ...]`, `git log`, and the
T3 thread search when the host offers it. A first report of an ordinary bug, a question or a change request with none
of these stays ordinary: no escalation and no extra worker.

On a trigger, say `Escalated: <trigger>` in one line and read `references/escalated-investigation.md` of
`fullstack-agents-debug` before any edit, delegation or conclusion. Escalation lasts across turns, compaction
and handovers until you report one of its five outcomes, and it changes no production or approval boundary.

### Levels and audit

Pick the level at intake and say it in one line, from complexity, risk, dependents and blast radius; never from file count,
line count or project name alone (`fullstack-agents-task-flow`, "Three levels"):

- **Light**: localized, low risk, well understood, or a question or report. Edit directly, run the closest check once,
  read your diff; no plan document, delegation, audit or suite.
- **Standard**: ordinary features, API changes, business logic, a bug whose cause is open. A few plan lines, the relevant
  regression tests; a Claude audit only for a named risk or a project requirement.
- **Critical**: authentication, authorization, data integrity, destructive migrations, production infrastructure, sensitive
  engine behaviour, genuinely complex architecture. Written plan, wider regression tests, one Claude audit.

Raise the level when evidence shows more risk. A v2 ledger with its delivery gate is for several dependent units, parallel
workers or work that outlives the session: bind it and the original requests before editing, and include the approved
requirements and decisions in worker briefs, checkpoint and resume.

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

## Resources

Reuse your own worktrees, stacks and builds (`scripts/fsa-resource preflight`). After work that created any, run
`scripts/fsa-resource review` and put its report unchanged in the final reply. Only the user's own `Approve RV<n>` removes
anything, through `answer RV<n>` and `cleanup RV<n>`.

## Turn ending and continuity

Outside T3, while ledger tasks are open:

- Answer a question asked mid-work in a commentary message and continue in the same turn. Progress reports are
  commentary, never the final message.
- Wait for `wait_agent` workers and shells inside the turn, with one long timeout; never poll with short waits or sleeps.
- Otherwise end the turn only when the ledger is done, or with a final line `Waiting on: you - <decision>`,
  `Paused: <user instruction>` or `Blocked: <cause>`. Only an explicit stop or pause from the user pauses work. The
  `Stop` hook enforces this; `FSA_STOP_GUARD=off` disables it.

Past about half the context window, write a checkpoint and continue from a fresh session.

## Token discipline

- Every tool call re-sends the whole conversation: put independent reads and searches in one call, and past about 100k of
  context give wide reads to a worker.
- Start every `spawn_agent` worker with `fork_turns: "none"` and a self-contained brief: exact paths, necessary skills,
  acceptance criteria, report format. Run at most two parallel workers.
- Search with `rg` first, then read at most 200 source lines per call. Scan each service and read each skill once while it
  remains in context. Keep Python, Rust and frontend idioms separate.
- Edit a coherent change directly; there is no file-count limit. Preserve enforced write allowlists and explicit
  project restrictions.
- As a delegated worker, when an expensive check has to wait for a lock, a queue or memory, do not wait or poll: return
  `source-ready` with the exact commands still owed. The lead runs them and accepts the work only when they pass.
- A passing check stays valid until its code, tests, dependencies, command or environment change. Measure a failing or
  timing-out check (state, logs, timings) before rerunning it.
- Format only the files you changed, unless the project declares its tree format-clean.
- Keep full logs on disk. Return summaries, precise citations and failing lines.
- For larger mechanical scans use the read-only bounded-extractor or `scripts/worker.py investigate`, and verify the lines
  it cites.

For recurring, independent checks, start fresh when scheduling supports it. Read the standing instructions and
the latest checkpoint. Fetch only changes since the last successful check. After success, replace the checkpoint
with at most ten lines covering the cursor, open work, decisions and next action. Keep ordinary coding and short
watches in the current session. Save large outputs locally and return only relevant lines.

## Runtime

Skills use `$fullstack-agents-<name>` or normal skill selection; there is no Claude `Skill` tool. Relative `references/`
and `scripts/` paths resolve beside that skill; bundle paths (`skills/`, `agents/`, `scripts/`) resolve from this bundle,
not from the application root. If a custom role is unavailable, give its guide to a built-in Codex worker
and never install project configuration silently. A hook does not prove that a skill was read.

Once the user approves them in `/hooks`, hooks inject this guide, record holds, keep open tasks moving and refuse an
unapproved removal of a Docker resource, database or worktree. No `Fullstack Agents bundle` line in your start context
means they did not run: run `python3 scripts/hook_health.py codex` from the bundle once and tell the user what it prints.
Never approve hooks yourself. Deploy holds, protected paths and destructive commands stay yours to honour, and so do the
checks and audit your level requires. Run checks from detected service roots, using project scripts
or the bundle's `scripts/validate.sh`. Report missing tools and skipped checks; never label them green.

## Progress and task list

Use the native plan tool when there are several steps, and nothing for one. With a ledger:

- Report every transition with `python3 scripts/phase.py --root ROOT --phase investigate`, then `plan`, `implement`,
  `validate`, `audit`, and `complete` only after the work is done. `ROOT` must remain the
  original session working directory; use the execution checkout for project commands and do not move the phase journal root.
- Keep a dedicated Markdown task file in the repository, registered with `scripts/tasks.py` under the actual lead session.
  Follow the task-flow task-tracking reference for statuses, leases, ownership, checkpoints and `adopt` (in Codex,
  ownership ends only with `close` or `release`). Never infer completion from a task status or worker activity.
