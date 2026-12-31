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
| When | Question, lookup, ordinary read-only investigation, report, doc-only edit | One deliverable within the edit budget, no carve-out; an escalated investigation | Any trigger below |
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
   or reproduction. An escalated investigation may end without a proven cause,
   at one of its outcomes.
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
4. **Validate** by "Proof and review" below. Run short known checks directly and save their output to a log.
   A `source-ready` unit is finished code with checks owed: run them, accept it only when they pass.
   Serialize checks that share a database, fixtures or a native build target. A read-only investigation needs source
   evidence, not a diff audit.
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
   broadening the work. Then run the affected checks and a scoped audit, passing the
   prior handoff with `--previous`. After two unsuccessful repairs, diagnose and change approach. Keep genuine blockers scoped.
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

## Proof and review

**Checks grow with the change and its risk.**

1. Start with the closest test that fails without the change, plus one lint and type check.
2. Add the tests that depend on the changed files: one command per runner, each naming a file, target or filter.
   Frontend: `npx vitest related --run <changed files>`. Zero tests found is never a pass.
3. Go wider only for a reason you can name: a shared contract or module changed, or the project, CI or the user requires
   it. A whole suite runs only on the user's request (`FSA_FULL_TESTS=1`).

Finish the edits, then lint and type check, then test. Fix all failures of one run together.

**A pass stays valid until something it depends on changes:** the code and tests in its scope, its dependencies, its
command or its environment. Age, a new owner, a commit of the same content or a review is not a reason to run it again.
This holds for the lead, workers and reviewers, on a shared checkout too. `fsa-task check run` applies it and answers
`reused`; without a ledger, keep the command and the hash of the touched files beside the log and compare them.

- Declare the real dependencies: shared modules, lockfile, test helpers, migrations. Keep documents out of a code check's
  scope, or a wording fix invalidates the tests.
- Run again (`--fresh`) when the result depends on a live service, rows that already exist in a database, or timing, and
  whenever you doubt that the scope is complete.
- After a later change, run only the checks it affects.
- Agree numeric tolerances with the user before the first benchmark.

**Review the whole change once, then only what moved.**

- Reopen every cited line before acting on a finding. Fix a small confirmed one yourself.
- A re-review gets the earlier verdict and the diff since. It covers the unresolved findings, the repair and the
  behaviour the repair affects, and carries over the earlier conclusions on files that did not change.
- When no code defect remains and the open point is evidence or an acceptance criterion, supply the evidence or ask the
  user. That needs no further full review.
- A reviewer reads the logs; a valid check is not run again for the review.
- An approval or final review that the user, the project or CI requires always stands.

## Headless Codex worker brief

```text
PLAN: none: the Codex lead owns the saved plan
ALLOWED_PATHS:
- app/example.py

SKILLS: fastapi
PATTERN: app/existing_example.py:20:80
TASK: implement the agreed change
ACCEPTANCE: concrete observable behavior
CHECKS: the exact bounded commands, or lead validates
```

Use exact repository-relative paths, at most eight by default. Keep small searches local.
For larger fact tables when delegation is authorized, use the read-only
bounded-extractor or `scripts/worker.py investigate` (GPT-6 Luna, low effort).
Verify cited lines and keep diagnosis with the lead; only the independent
investigation of an escalated case asks a worker for its own explanation. Implementation inherits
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

Choose a coherent deliverable with observable acceptance criteria, not a quota of files or phases. Reuse the current scan, source evidence, plan and loaded skills until an assumption changes. Once the cause and required behavior are established and a change was asked for, implement; another investigation needs a named unresolved question.

Default file budgets size briefs; they are not user approval gates. The lead may extend a bounded read-only investigation to directly related source/assets without asking the user. A worker reports the needed paths and continues independent work; the lead answers promptly. Explicit project prohibitions and enforced write allowlists still apply: amend the brief before writing a newly required path.

When delegation is authorized, give independent implementation and validation work to available workers with disjoint write ownership. Do not serialize unrelated units behind a single worker. Resume an idle worker using the runtime's task/follow-up operation; a message that does not start execution is not a dispatch. Track actual activity, and clear activity when work pauses or finishes.

For a program of several units, write the dependency graph once, at intake, as ledger steps: per unit its write set (files), its prerequisites (code, commit or rollout order) and the shared resources its checks use (test database lock, build directory, host limits). Then, every time a worker or check finishes, dispatch every unit whose prerequisites are met and whose write set is disjoint from every running and every uncommitted unit, up to the project's concurrency limits; never leave a ready unit queued behind an unrelated one. While a unit is blocked, write its migration, contract and brief so it starts the moment it unblocks. Commit order follows the graph, not the dispatch order: a unit whose files overlap an uncommitted unit waits for that commit. Write a brief and confirm it was saved before dispatching it, never in the same step. When the implementer cannot run the project's database tests, the brief names fixtures from test files the lead has seen pass, and the lead runs those suites as soon as the unit lands.

If progress stalls, inspect actual worker/tool activity and the outstanding dependency, then remove the bottleneck or rebalance the work. Explain concrete completed behavior and the next deliverable; repeated planning or status updates do not count as implementation.

Keep operation boundaries aligned with delivery: perform one native reload after
an integrated batch passes, then verify readiness. Avoid restarting services for
each worker fragment; account for automatic watchers before concurrent edits.
A status question or continuation does not restart intake, planning or completed
checks. Keep the task registration bound to the session cwd even when operating
on a second repository; do not overwrite it with that repository's task ledger.

## Delegating in T3

In T3 keep the selected lead. Follow explicit user choices first, then host routing. Only fill unspecified
settings from the FSA session, project and default routes using `t3_routing.py target TASK`. Report unavailable
choices without substitution. T3 manages dispatch, concurrency, retries, completion, context and continuation.
Keep project holds, acceptance criteria, evidence and required independent reviews. Standalone orchestration
instructions below apply only outside T3. Use the routing script's status command for `/fsa status`.

Include scope and verification requirements. ROUTE, UNIT and REPORT are optional. Reuse captured user
decisions. In T3 a control lift or narrowing can omit --request when --quote matches one later user
request in this thread. Never manufacture a prompt, infer consent, or release a hold on worker evidence.

## Ending a turn outside T3

While ledger tasks are open, answer mid-work questions and continue. Wait for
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

Use `batch --root ROOT --file LEDGER --input FILE` for progress (updates array with id, status,
note, owner or activity and optional top-level checkpoint). Keep decisions, blockers, approval
quotes and done gates distinct. Report changes and pending IDs, expanding new questions.
On resume use `recover --compact --cwd ROOT` and expand missing, stale or ambiguous records.
Never infer approval or success from a worker event. Keep user messages separate even if they
contain a completion notice.

In T3 honor explicit user choices and host routing before FSA defaults. Use supported
host delegation with a fresh task per review. Validate the target against host capabilities,
stop that dispatch on mismatch, and use completion events without polling. Outside T3 use
native project bindings. Never silently switch models or equate an unavailable audit with PASS.
