---
name: fullstack-agents-task-flow
description: Run the Codex-led fullstack change flow with a bounded Claude audit and scoped Codex repairs. Use at intake for investigation, planning, implementation, review and validation.
---

# Codex-led task flow

Codex owns investigation, planning, implementation, validation, repairs and the final result. Opus, through Claude, only audits completed changes as an independent bounded read-only auditor.
Read the bundle's `AGENTS.md` for runtime bindings and token discipline.

## Three tiers

Pick the tier at intake and say it in one line. Move up when a higher tier's trigger appears.

| | Simple | Medium | Complex |
|---|---|---|---|
| When | Question, lookup, read-only investigation, report, doc-only edit | One deliverable within the edit budget, no carve-out | Any trigger below |
| Tracking | None | The native plan tool only | The repository ledger and phase journal only |
| Plan | None | One line | Written, at most 40 lines |
| Delegation | None | None by default | Per unit, only when the lead cannot finish within budget |
| Checks | None beyond the evidence | One lint and type check after the last edit, focused tests, one final scoped run | Impact-selected tests per unit, one final run by one owner |
| Review | None | Self-audit; Claude audit only when the project requires it | Claude audit plus lead verification |

An edit to a gated file makes a simple task medium. Complex triggers: a delegated implementer or parallel workers; a
carve-out path; more files than the budget; a migration, deploy, service reload or production action; a wire-contract,
ownership or architecture change; another session working on the same paths; or the user asks for tracking. In every
tier the safeguards, lane skills, evidence rules and the audit of your own diff still apply. Never keep the same task
in two stores. The steps below describe complex work; the other tiers skip what their column drops.

## Steps

1. **Investigate.** Before any branch or worktree decision, resolve the project
   execution binding from project instructions and the configured development
   launcher (for example, a `ucm` symlink) or known existing development checkout.
   Follow the bound checkout's current rules even if the session started from a
   stale default-branch checkout. Check `git status --short` there and preserve
   other work. Search before broad reads. Load only the applicable lane skills;
   scan once for source changes. Establish the actual cause with source evidence
   or reproduction.
2. **Plan.** Keep a saved plan to approximately 40 lines: outcome, exact files,
   acceptance criteria, minimal checks, risks. Resolve only material ambiguity.
   Existing authorization permits continuing; do not add approval round trips.
3. **Implement.** Edit a coherent change directly within the project's enforced
   budget; project risk paths and write allowlists win. File count alone does not
   require another worker. Use a native Codex role (`spawn_agent` with
   `fork_turns: "none"` and a self-contained brief) or `scripts/worker.py` when
   delegation is authorized and an independent unit improves throughput. Codex workers return evidence; the lead retains
   ownership. Do not dispatch the original Claude-first `codex-task.sh` here. For
   a bare-metal binding, work directly in the existing bound development checkout
   and branch. If an older worktree holds the reviewed change, apply it there
   while preserving existing work; do not create another worktree or merge changes
   into main.
   For complex work, bind original user decisions via `delivery --input` before editing.
   Follow the delivery format in [task tracking](references/task-tracking.md). Preserve IDs on resume and handoff.
4. **Validate.** Load the needed skills and finish all edits and test proofs first, then lint and type check, then the
   tests, once each. Review the completed deliverable and use its affected checks. Select frontend tests by dependency
   (`npx vitest related --run <changed files>`, "Frontend test selection" in the guide); zero tests found is never a pass.
   A `source-ready` unit is finished code with checks owed: run them, accept it only when they pass.
   Run known local checks that finish in about a minute with short output directly,
   saving their output to a log; delegating them adds avoidable startup overhead.
   Reuse only protected matching evidence. On shared trees commission one integrated check after
   affected writers finish. Read its log once. Never reuse a previous shared-tree run.
   Serialize checks sharing database names, fixture state or a native build target;
   parallelize only independent resources. Fix failures in one batch, verify once.
   Save logs and identify their source revision. Read-only
   investigations need source verification rather than a fabricated diff audit.
5. **Claude audit** (complex work, or when the project requires it). Audit once per coherent deliverable after required checks
   have finished and passed. Do not audit a moving diff, each worker fragment,
   formatting-only follow-ups, or a test run whose result is still pending.
   Include successful check evidence and existing context in the saved plan.
   For that completed change, call the bundle's
   `scripts/handoff.py --root ROOT --plan PLAN --files FILE...`. Include narrowly
   scoped `--context path:start:end` ranges when the diff alone is insufficient.
   Exit 0 means PASS; exit 3 means issues; exit 2 means the audit could not finish.
   The auditor has no tools and receives only the bounded evidence packet.
   An explicit `--previous` PASS is reused without calling Claude only when the
   source, context, plan, base, model and audit contract are identical.
6. **Repair.** Read `handoff.json` and `repair-brief.md`. Reopen every cited source
   location; reject unsupported findings with evidence. Fix confirmed issues
   only within their repair scope. A new required path must be surfaced before
   broadening the work. Revalidate and rerun the focused audit, including the
   prior handoff as context using `--previous`. After two unsuccessful repairs, diagnose and change approach. Keep genuine blockers scoped.
7. **Conclude.** Import the independent PASS with `delivery --review <handoff.json>` before final done. State what changed, checks run, audit verdict, and limitations.
   An incomplete Claude audit remains incomplete. Do not claim approval from a
   worker's summary or start a deploy merely because checks passed. Bare-metal
   implementation is complete only after authorized changes are integrated and
   committed to the bound development branch and affected native services are
   reloaded with the project command. Verify the target database and service
   binding first. "Do not deploy" prevents merges into main, production publication,
   and Docker production app image builds or restarts; it still permits an
   authorized native development reload or development migration unless the user
   explicitly forbids reloads, migrations, or commits. Never infer permission to
   mutate production from development authorization.

## Headless Codex worker brief

```text
PLAN: none: the Codex lead owns the saved plan
ALLOWED_PATHS:
- app/example.py

SKILLS: fastapi senior-engineer
PATTERN: app/existing_example.py:20:80
TASK: implement the agreed change
ACCEPTANCE: concrete observable behavior
CHECKS: the exact bounded commands, or lead validates
```

Use exact repository-relative paths, at most eight by default. Keep small searches local.
For larger fact tables when delegation is authorized, use the read-only
bounded-extractor or `scripts/worker.py investigate` (GPT-6 Luna, low effort).
Verify cited lines and keep diagnosis with the lead. Implementation inherits
the configured model. Worker `--model` overrides the model and uses configured effort. Implementation scope is audited after execution; the workspace
sandbox is not a per-file allowlist. Isolate concurrent writers in worktrees
unless project instructions bind development to an existing bare-metal checkout;
that same-checkout binding wins and no additional worktree is created.
Investigative briefs require `FILES:` and `REPORT:`; ask for facts with source
locations, not an unbounded repository sweep. Test-writing briefs name a
`PATTERN:` example so the worker does not browse unrelated test suites.

## Explicit workflow progress

For complex work report every transition with the bundle's CLI:

```bash
python3 scripts/phase.py --root ROOT --phase investigate
```

Keep `ROOT` equal to the original session working directory so the journal
matches the exact startup path. Run project commands from the separately resolved
execution checkout without changing the phase journal root.

Use `plan`, `implement`, `validate`, and `audit` as the work advances; report
`implement` again for repairs, followed by validation and audit. Report
`complete` only after the work is actually complete. The session defaults to
`CODEX_THREAD_ID`; use `--session ID` when it is absent. Atomic journals live in
`$CODEX_HOME/fsa-flow` (default `~/.codex/fsa-flow`); `--state-dir` overrides this
location.
Phase writes need no user approval. Their bounded history records progress and
never replaces checks, audit evidence, or authorization for commit/deploy.

## Session task ledger

For complex work, create and register (bind) a dedicated repository Markdown task file at intake,
before the first investigation, brief or dispatch, and update task statuses as work changes.
Use canonical `in_progress` (legacy `running` normalizes to it); progress is not proof of execution.
Four-column task tables remain supported; optional Owner, Activity and Active until columns
report a short agent activity lease. Set owner/activity on assignment/start, renew only during
actual work, and clear `--active-for 0` on worker exit, waiting or shell completion. Active
requires `in_progress`, owner, activity and an unexpired lease; it is not a verified PID.
Do not mark done until required checks and audit are complete. Read
[task tracking](references/task-tracking.md) for the helper, format and completion rules.

## Keep work moving

Choose a coherent deliverable with observable acceptance criteria, not a quota of files or phases. Reuse the current scan, source evidence, plan and loaded skills until an assumption changes. Once the cause and required behavior are established, implement; another investigation needs a named unresolved question.

Default file budgets size briefs; they are not user approval gates. The lead may extend a bounded read-only investigation to directly related source/assets without asking the user. A worker reports the needed paths and continues independent work; the lead answers promptly. Explicit project prohibitions and enforced write allowlists still apply: amend the brief before writing a newly required path.

When delegation is authorized, give independent implementation and validation work to available workers with disjoint write ownership. Do not serialize unrelated units behind a single worker. Resume an idle worker using the runtime's task/follow-up operation; a message that does not start execution is not a dispatch. Track actual activity, and clear activity when work pauses or finishes.

For a program of several units, write the dependency graph once, at intake, as ledger steps: per unit its write set (files), its prerequisites (code, commit or rollout order) and the shared resources its checks use (test database lock, build directory, host limits). Then, every time a worker or check finishes, dispatch every unit whose prerequisites are met and whose write set is disjoint from every running and every uncommitted unit, up to the project's concurrency limits; never leave a ready unit queued behind an unrelated one. While a unit is blocked, write its migration, contract and brief so it starts the moment it unblocks. Commit order follows the graph, not the dispatch order: a unit whose files overlap an uncommitted unit waits for that commit. Write a brief and confirm it was saved before dispatching it, never in the same step. When the implementer cannot run the project's database tests, the brief names fixtures from test files the lead has seen pass, and the lead runs those suites as soon as the unit lands.

Batch validation and one independent audit around the completed deliverable, including coupled worker changes. Do not audit each exploratory step, asset or file separately. Re-run only checks affected by repairs or new evidence. Preserve required lane gates, audit independence and authorization boundaries.

If progress stalls, inspect actual worker/tool activity and the outstanding dependency, then remove the bottleneck or rebalance the work. Explain concrete completed behavior and the next deliverable; repeated planning or status updates do not count as implementation.

Keep operation boundaries aligned with delivery: perform one native reload after
an integrated batch passes, then verify readiness. Avoid restarting services for
each worker fragment; account for automatic watchers before concurrent edits.
A status question or continuation does not restart intake, planning or completed
checks. Keep the task registration bound to the session cwd even when operating
on a second repository; do not overwrite it with that repository's task ledger.

## Delegating in T3

Start every `delegate_task` brief with these lines; the hook refuses a brief without them:

```text
ROUTE: <task>
UNIT: <ledger row or deliverable>
REPORT: /absolute/path.md - put all evidence there; reply in at most 10 lines: status, files, checks owed, blockers, this path (a delivery audit replies with only its JSON verdict)
```

`ROUTE` classifies the work and fixes model and effort. A `-complex` row is for work whose cause, design or risk is still
open; a known change uses the plain row. A plan needs no `REPORT`. Read the report file and the logs it names before you
accept the unit: the short reply is not evidence. A build or test run of more than a few minutes goes to a `ROUTE: test`
child, unless the project's rules reserve it for the lead; run a shorter one yourself with one long wait.

## Ending a turn

In T3 a finished `delegate_task` child starts your next turn; nothing else restarts a Codex turn after its final
message. While ledger tasks are open, answer a mid-work question in a commentary message and continue in the same turn;
progress reports are commentary. When only delegated tasks remain, end with `Waiting on: delegated task <title>`; a task you
stopped never wakes you. Wait for
`wait_agent` workers and shells in the turn with one long timeout, never with short polls or sleeps. Otherwise end the
turn only when the ledger is done or with a final line
`Waiting on: you - <decision>`, `Paused: <user instruction>` or `Blocked: <cause>`. The bundle's
`Stop` hook enforces this (see `AGENTS.md`, "Turn ending and continuity").

## Coordinating a change

Use `scripts/tasks.py` from this bundle. Check project carve-outs and semantic risks (including migrations,
security, ownership, recovery and telephony) before counting distinct gated paths. Delegate risky
work even for one file. Never split to evade a limit. Check actual changed paths again before
acceptance. Preserve project authorizations, locks and all per-unit tests, commits and reviews.
For a new ledger combine the initial wave with `init --schedule FILE`.
For overlapping or parallel work use `schedule --root ROOT --input FILE` with current claims.
JSON has done and opened arrays plus jobs with id, state (active/ready/blocked), kind
(write/verify/review), paths, inputs, needs, resources and risks arrays. Include all affected
dependencies, active writers and shared resources. List exact files for writes. Opened includes
every uncommitted gated file directly edited by this session. Active write claims also reserve capacity. The result is advisory. Refresh on change.
A review needs the verification job. Batch compatible checks. Never validate a moving target.
Pass repeated --resource NAME flags to check run for shared build and fixture locks.
Only a trusted harness with an isolated protected checkout separate from the ledger may pass
--isolated-context FILE to check run. Declare FILE as a snapshot-relative scope input. Supply JSON with protected true and nonempty snapshot,
toolchain, environment, schema and fixtures identities. Declare all dependencies, test inputs
and environment names in the scope. Never self-attest protection for an ordinary worktree.
A reuse hit returns reused true with the existing log. Verify the evidence before acceptance.

Use `batch --root ROOT --file LEDGER --input FILE` for progress (updates array with id, status,
note, owner or activity and optional top-level checkpoint). Keep decisions, blockers, approval
quotes and done gates distinct. Report changes and pending IDs, expanding new questions.
On resume use `recover --compact --cwd ROOT` and expand missing, stale or ambiguous records.
Never infer approval or success from a worker event. Keep user messages separate even if they
contain a completion notice. One independent audit per required boundary. On repair recheck
findings and affected regressions, broadening for changed risk or scope.

In T3 honor explicit user model/effort, then session, project and default routes. Use supported
host delegation with a fresh task per review. Validate the target against host capabilities,
stop that dispatch on mismatch, and use completion events without polling. Outside T3 use
native project bindings. Never silently switch models or equate an unavailable audit with PASS.
