---
name: task-flow
description: Lead operating flow — light or full path, direct edit or delegation, briefs, scans, audit and retries. Before the first source edit, delegation or wide scan.
---

# Agent task flow

Codex handles implementation, repairs, triage scans and first drafts by default.
Select Claude Sonnet with `FSA_IMPLEMENTER=claude` or `/fullstack-agents:implementer claude`.
`IMPLEMENTER:` in a brief wins over `FSA_IMPLEMENTER`. In T3 the `/fsa` routing table is the only
engine and model source, and a brief line or flag that disagrees with it is refused. Opus leads, writes plans and briefs,
reads diffs and logs, reviews the work and draws the conclusion.
Run a short focused batch directly. For delegated checks use one test-runner per stable group
(`scripts/fsa-worker run --role test-runner --prompt-file <file>`, Bash `run_in_background`),
exact `COMMANDS:` and a `LOGS:` directory. Delegated labour always runs as its own
session (its own herdr tab, session id and scope card); only bounded-extractor,
diff-reviewer and web-researcher stay in-process Agent calls (`worker-gate` hook).
Include database tests through the project's test script. Read the summary and failure
lines from the saved logs yourself. A short scoped check batch may stay inline
in Bash. The project's `CLAUDE.md` supplies bindings and wins over defaults.

## Light path and full path

Pick the path at intake and say which in one line. **Light** is the default for:
questions and read-only research without implementation or release claims.
On the light path, skip the task ledger, `fsa-usage` calls and detailed guide.
A single focused check may run inline. Tee its output to a log. Skip manual
`team-board` calls (the `reply-classify` Stop hook marks a waiting reply). Lane
skills, the evidence rules and the audit of your own diff still apply.

Use **full** for all implementation. Escalate the moment any of these holds: a delegated implementer or
parallel workers; a carve-out path; more files than the budget; a migration,
deploy, service reload or production action; a wire-contract or ownership change;
another session working on the same paths; or the user asks for tracking. The
full path is everything below, including the ledger and team-board lifecycle.

## Always-loaded contract

0. Taking from another system: when the user asks to take, copy or bring a
   component, hook, page or feature from another repository or system (not a
   licence-restricted reference the project forbids copying), ask before any plan:
   "Copy it with `cp` and adapt imports, or study it and reimplement?" Default the
   question to copy. On copy: the lead copies the files and their missing
   dependencies verbatim with `cp` (the user's answer authorizes the write-guard
   override for those copies), then one implementer unit only adapts imports, glue
   and tokens without rewriting logic, and the audit diffs each copy against its
   original. Implementers cannot read outside the repository: copy first, never
   brief a worker to read the other system's paths.
1. Investigate: load lane skills; search then bounded reads. Measure server vs
   browser time for latency. Establish causes from source/reproduction.
2. Plan first in Claude: at most 40 lines; outcome, files/sites, acceptance,
   minimum tests/commands, deploy class (bare-metal: the services to reload), risks.
   A full-path plan with a migration, wire-contract or ownership change,
   is saved and given one `diff-reviewer` `LENS: plan` pass (plan or brief, plus cited files) before
   dispatch; its findings are hypotheses you verify, as in the audit. Fix a confirmed `gap:` in
   the saved plan or brief text before dispatch, never by answering the reviewer.
   If a migration, constraint or wire contract would lock in a product model the request
   leaves open (cardinality, ownership or ordering), state the proposed model in one line
   in the plan. Record the question on the affected row with `fsa-task block --kind user`.
   Only the unit that locks in the model waits for the answer. If the user has a standing
   “do not gate” instruction, proceed and include the model and the cost of reversing it
   in the report as a scope note.
3. Implement: direct edits only within the project budget and outside risk paths.
   Re-editing an opened path is free. Live worker paths belong to that run until
   it finishes. Vendored forks, migrations and ownership/lifecycle code always
   go to the implementer; scope these risks to the actual process-owning tree.
4. Audit: read touched-path diff; check scope, architecture, lanes, wire contract
   and UI accessibility. Reuse a passing check (decision D6) only when its
   inputs were protected for the whole run — an isolated snapshot no other
   writer can reach — and its recorded fingerprint matches the current inputs.
   A shared working tree is never protected (other sessions, editors,
   implementers writing outside ALLOWED_PATHS, shared build caches): rerun the
   affected checks there and report "reuse unavailable: shared tree". Reading
   the log of a check commissioned for the current state is evidence, not reuse.
   Finish all writers and required checks before one audit of the coherent
   deliverable. Serialize checks sharing fixture databases or native build state.
   Run one fast compile/lint check (Rust: scoped clippy, which type-checks) on the
   integrated state before any test, not again merely because work changed hands;
   long test runs split into target groups (none counts as passed unless it finished);
   then only the affected test targets, every touched crate/package in one invocation
   and each naming a test file, target or filter for this session's tasks (a whole
   suite only on the user's request, with `FSA_FULL_TESTS=1`; `command-guard` refuses
   it otherwise). Dispatch independent units
   while long test runs execute. A mechanical change repeated across many files is one
   unit with `FSA_MAX_ALLOWED_PATHS` raised to the file count, never several 8-path units.
   Mark every acceptance item with evidence. Worker findings stay
   hypotheses until verified; confirmed repairs go back in bounded briefs.
5. Loop: pass raw failing lines, not entire logs. No fixed retry limit: after two failed repairs of
   one approach, establish the root cause and change the approach inside the approved scope. Record a
   blocker only when progress is genuinely prevented. Skipped surfaces never count as green.

## Briefs and scans

Briefs are at most 30 lines: goal, `PLAN:`, exact `ALLOWED_PATHS:` (eight by
default), authoritative document, known-red baseline, numbered `ACCEPTANCE:`
with runnable checks, one `BUILD:` command the implementer sandbox can run (no `sg`,
`docker` or host-group tricks; a project "Implementer BUILD" binding wins), forbidden moves. Name known sites/
ranges; test changes get a `PATTERN:` example. Attach only needed skills.
Frontend briefs state first-paint data and post-hydration request budget
(zero for primary content). The lead loads `nextjs` before writing the brief.
A frontend brief that creates or changes a page, sheet or table copies the applicable
`data-table` "Page contract" bullets (or lists `data-table` under `SKILLS:` and names
`references/edit-sheet-pattern.md`) and states what each sheet's View, Edit and Create show.

Search → ranged reads → bounded extraction only if the narrowed set is still
too wide. Delegated scans need exact `FILES:` and `REPORT:` table contracts
(`file:line` plus values); ask for facts, never conclusions. Codex `investigate` is the default delegated scan.
If Codex is unavailable, use bounded-extractor. Grok investigation is opt-in. Filter passing noise, deny dependency/
build/archive reads. Batch checks once per workspace/task group, not per edit.

## Conditional detail

Read these detailed guide sections when their condition applies:

- Dispatch: Briefs, Parallel implementation, Watching a run. Split larger work
  into independent, non-overlapping units; honor project host/concurrency limits.
  Stall ladder: 5 min no change, inspect engine activity and record it; 5 more,
  stop the engine process and redispatch once; any observed change drops one
  level; a second hang is reported.
- Audit: Auditing, including applicable security/UX/code lenses. Reopen findings.
  Frontend changes require the real first-paint trace; lists need list-loading
  rules. Performance complaints load the guide's sweep requirements first.
- Wide reads: Scanning wide. Narrow before spending a model.
- Worker sessions: Visible workers. Inside herdr every worker gets its own tab;
  outside herdr it runs headless as its own session.
- Intake/progress/replies: Reporting the phase; Working alongside other sessions.
  Chain team-board phase/step updates onto a command you already run, never a call
  of their own; `reply-classify` marks a reply needing the user. Locks cover only
  shared operation windows, not builds/peer work.
- Missing/changed project values: Project bindings. An unset binding means the
  route is unavailable; do not invent project defaults.

Reuse sections already in context. Do not reload the whole skill/guide for each
prompt, brief or audit reminder. Detailed rules remain authoritative.

## Detailed guide

Complete rules/examples: [references/skill-guide.md](references/skill-guide.md).
Read shared requirements and relevant sections before acting. Use bounded reads
(200 lines by default, project limits win); do not load every example or reread
sections still in context. Prose/code paths resolve beside this `SKILL.md`;
Markdown links are relocated.

- Line 12: Roles
- Line 30: The size threshold
- Line 61: Briefs
- Line 171: Parallel implementation
- Line 192: Visible workers (worker sessions)
- Line 208: Watching a run
- Line 242: Auditing
- Line 312: Scanning wide
- Line 342: Cost discipline
- Line 355: Reporting the phase
- Line 393: Working alongside other sessions
- Line 404: Project bindings

## Task list visible in the dashboard

For full-path multi-step implementation, create and register (bind) a dedicated repository Markdown task file at
intake (also for single edits), as soon as the path is full and before the first investigation, brief or dispatch, so the user's work items
show from the start; update task statuses as work changes, and verify the live session Tasks section. Read
[task tracking](references/task-tracking.md) for the helper, format and completion rules.
Before edits bind original decisions with `delivery --input`. Give the existing diff-reviewer one DELIVERY packet
with source and actual scenario evidence. Import its independent verdict with `delivery --review` before final done.
Keep one row per deliverable; repairs and checks stay in that row until its checks and audit pass,
never a follow-up row and never one row per phase (its "Granularity and update cadence"). A brief's `TASK: <ledger.md>#<ROW-ID>` line lets the dispatcher update that row.
Claude Code's built-in task tools (`TaskCreate`/`TaskUpdate`) also show on the dashboard and hold the turn when no
ledger is bound; name a task `<ROW-ID>: …` and its completion is gated on that row's evidence (task-tracking,
"Built-in task list").

## Keep work moving

Choose a coherent deliverable with observable acceptance criteria, not a quota of files or phases. Reuse the current scan, source evidence, plan and loaded skills until an assumption changes. Once the cause and required behavior are established, implement; another investigation needs a named unresolved question.

Default file budgets size briefs; they are not user approval gates. The lead may extend a bounded read-only investigation to directly related source/assets without asking the user. A worker reports the needed paths and continues independent work; the lead answers promptly. Explicit project prohibitions and enforced write allowlists still apply: amend the brief before writing a newly required path.

When delegation is authorized, give independent implementation and validation work to available workers with disjoint write ownership. Do not serialize unrelated units behind a single worker. Resume an idle worker using the runtime's task/follow-up operation; a message that does not start execution is not a dispatch. Track actual activity, and clear activity when work pauses or finishes.

For a program of several units, write the dependency graph once, at intake, as ledger steps: per unit its write set (files), its prerequisites (code, commit or rollout order) and the shared resources its checks use (test database lock, build directory, host limits). Then, every time a worker or check finishes, dispatch every unit whose prerequisites are met and whose write set is disjoint from every running and every uncommitted unit, up to the project's concurrency limits; never leave a ready unit queued behind an unrelated one. While a unit is blocked, write its migration, contract and brief so it starts the moment it unblocks. Commit order follows the graph, not the dispatch order: a unit whose files overlap an uncommitted unit waits for that commit. Write a brief and confirm it was saved before dispatching it, never in the same step. When the implementer cannot run the project's database tests, the brief names fixtures from test files the lead has seen pass, and the lead runs those suites as soon as the unit lands.

Batch validation and one independent audit around the completed deliverable, including coupled worker changes. Do not audit each exploratory step, asset or file separately. Re-run only checks affected by repairs or new evidence. Preserve required lane gates, audit independence and authorization boundaries.

If progress stalls, inspect actual worker/tool activity and the outstanding dependency, then remove the bottleneck or rebalance the work. Explain concrete completed behavior and the next deliverable; repeated planning or status updates do not count as implementation.

Audit completed evidence, not moving worker fragments or pending test runs.
After repairs, rerun only affected checks and the scoped audit. Reuse loaded
skills, the cached scan and existing plan across status questions and continuations.
Reload native services once per integrated batch after required checks pass;
account for automatic watchers before concurrent edits. Keep task registration
bound to the session cwd when operating on a second repository.

## Ending a turn

While ledger tasks are open, an answer or a progress report is not the end of the work: answer
briefly and continue. End the turn only when the ledger is done or with a final line
`Waiting on: you - <decision>`, `Waiting on: <background task>`, `Paused: <user instruction>` or
`Blocked: <cause>`; `Waiting on: you` names a real decision, never the next step of authorized work. The plugin's `stop-guard` hook enforces this from the session ledger (three
continuations per unchanged ledger; `FSA_STOP_GUARD=off` disables it). Mark finished or abandoned
tasks in the ledger so it never holds a turn open on stale rows.

A question for the user blocks only its row and the rows that depend on it, never the session.
Record it with `fsa-task block --kind user` (question, options, recommendation, why the user must
decide, the rows it blocks), keep the checkpoint of the affected row, and take the next independent
row at once. List every open question in each progress report under pending decisions. When the
user answers, resolve the blocker, update the row and resume it from its checkpoint; authorized work
needs no second approval. `Waiting on: you` ends a turn only when no independent eligible row
remains. Approval gates stay: a new assignment, an unapproved plan, a scope change, a user hold and
a destructive action outside the approved scope block the work they cover.

## Coordinating a change

Use `scripts/fsa-task` from this bundle. Check project carve-outs and semantic risks (including migrations,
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
