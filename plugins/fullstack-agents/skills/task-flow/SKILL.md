---
name: task-flow
description: Lead operating flow — the three work levels, direct edit or delegation, briefs, scans, audit and retries. Before the first source edit, delegation or wide scan.
---

# Agent task flow

The lead plans, writes briefs, reads diffs and logs, and draws the conclusion. Implementers supply labour.
The project's `CLAUDE.md` supplies bindings and wins over defaults. Who runs the workers: "In T3" or "Outside T3" below.

For recurring, independent checks, start fresh when scheduling supports it. Read the standing instructions and
the latest checkpoint. Fetch only changes since the last successful check. After success, replace the checkpoint
with at most ten lines covering the cursor, open work, decisions and next action. Keep ordinary coding and short
watches in the current session. Save large outputs locally and return only relevant lines.

## Three levels

Pick the level at intake and say it in one line. Where a project rule still says simple, medium or complex, read light,
standard or critical.

| | Light | Standard | Critical |
|---|---|---|---|
| When | Localized, low risk, well understood: wording, styling, docs, config, a small fix with a known cause; any question, lookup or report | Ordinary features, API changes, business logic; a bug whose cause is still open; an escalated investigation | A mistake is costly or hard to undo: authentication, authorization, data integrity, destructive migrations, production infrastructure, sensitive engine behaviour (media, telephony, recovery, process ownership), a genuinely complex architecture change |
| Plan | None | A few lines in the conversation | Written, at most 40 lines: risks, rollback, checks |
| Checks | The closest check of what changed, once | The regression tests of the changed behaviour, one lint and type check | Those plus the tests of every dependent surface and of the failure paths |
| Review | Read your own diff | Self-audit; independent only for a named risk or a project requirement | One independent review, then lead verification |

Judge what the change can break, who depends on it and how hard it is to undo. File count, line count, the folder or the
project name never set the level by themselves: a comment in an engine file is light, one line in a permission check is
critical. In doubt take the lower level and name what would raise it, unless the doubt
is about something in the critical row. Raise it when evidence shows more risk
(an unexpected caller, a failed check, a shared contract), for the affected part only; lower it again when the risk is ruled out.

These follow their own trigger, not the level:

- **Tracking**: the native task list when there are several steps. The repository ledger only for several dependent units, parallel
  workers, work that must outlive the session, or when the user asks for tracking. Never keep the same task in two stores.
- **Delegation**: for independent units that save time, when the user asks, or for a protected path, which the guard reserves for
  an assigned implementer. That decides who edits, not the level. Otherwise do the work yourself.
- **Safeguards**: holds, guards, production rules, lane skills, evidence rules and explicit project or user requirements
  apply at every level.

Light and standard work skips `fsa-usage` calls, the detailed guide (except a section a rule names) and `team-board` calls.

## Always-loaded contract

0. Taking from another system: when the user asks to take, copy or bring a
   component, hook, page or feature from another repository or system (not a
   licence-restricted reference the project forbids copying), ask before any plan:
   "Copy it with `cp` and adapt imports, or study it and reimplement?" Default the
   question to copy. On copy: the lead copies the files and their missing
   dependencies verbatim with `cp` (carve-out paths still need their override), then one implementer unit only adapts imports, glue
   and tokens without rewriting logic, and the audit diffs each copy against its
   original. Implementers cannot read outside the repository: copy first, never
   brief a worker to read the other system's paths.
1. Investigate: load lane skills; search then bounded reads. Measure server vs
   browser time for latency. Establish causes from source/reproduction. An escalated investigation follows
   `references/escalated-investigation.md` of `debug` and may end without a proven cause.
2. Plan as the level says. A written plan states outcome, files/sites, acceptance,
   minimum tests/commands, deploy class (bare-metal: the services to reload), risks.
   A critical plan that locks in something hard to reverse (a data model, a migration, ownership)
   is saved and given one `diff-reviewer` `LENS: plan` pass (plan or brief, plus cited files) before
   dispatch; its findings are hypotheses you verify, as in the audit. Fix a confirmed `gap:` in
   the saved plan or brief text before dispatch, never by answering the reviewer.
   If a migration, constraint or wire contract would lock in a product model the request
   leaves open (cardinality, ownership or ordering), state the proposed model in one line
   in the plan. Record the question on the affected row with `fsa-task block --kind user`.
   Only the unit that locks in the model waits for the answer. If the user has a standing
   “do not gate” instruction, proceed and include the model and the cost of reversing it
   in the report as a scope note.
3. Implement: edit directly outside risk paths; there is no file-count limit. Live worker
   paths belong to that run until it finishes. The project's protected paths (`carve_outs`, or its own list) go to the
   implementer even for one file.
4. Audit: read the touched-path diff; check scope, architecture, lanes, wire contract
   and UI accessibility, and mark every acceptance item with evidence. "Proof and review" says which checks and
   reviews are due. A `source-ready` unit is finished code with checks owed: run them, accept it only when they pass.
   A mechanical change repeated across many files is one unit with `FSA_MAX_ALLOWED_PATHS` raised to the file count,
   never several 8-path units.
5. Loop: pass raw failing lines, not entire logs. No fixed retry limit: after two failed repairs of
   one approach, establish the root cause and change the approach inside the approved scope. Record a
   blocker only when progress is genuinely prevented. Skipped surfaces never count as green.

## Proof and review

**Checks grow with the change and its risk.**

1. Start with the closest test that fails without the change, plus one lint and type check.
2. Add the tests that depend on the changed files: one command per runner, each naming a file, target or filter.
   Frontend: `npx vitest related --run <changed files>`. Zero tests found is never a pass. A light change usually ends at step 1;
   where no test covers it (wording, styling, docs), look at the result instead of writing one.
3. Go wider only for a reason you can name: a shared contract or module changed, or the project, CI or the user requires
   it. A whole suite runs only on the user's request (`FSA_FULL_TESTS=1`).

Finish the edits, then lint and type check, then test. Fix all failures of one run together. A change to what a
frontend page loads, or when, also needs its first-paint trace from a real browser (guide, "Auditing").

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

**Review the whole change once, then only what moved.** The level says whether an independent review is due.

- Reopen every cited line before acting on a finding. Fix a small confirmed one yourself.
- A re-review gets the earlier verdict and the diff since. It covers the unresolved findings, the repair and the
  behaviour the repair affects, and carries over the earlier conclusions on files that did not change.
- When no code defect remains and the open point is evidence or an acceptance criterion, supply the evidence or ask the
  user. That needs no further full review.
- A reviewer reads the logs; a valid check is not run again for the review.
- An approval or final review that the user, the project or CI requires always stands.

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
(`file:line` plus values); ask for facts, never conclusions (the independent investigation of `debug` is the exception).
Filter passing noise, deny dependency/build/archive reads.

## Detailed guide

[references/skill-guide.md](references/skill-guide.md) holds the detail. Open a section when its topic comes up:

- a UI diff, list page, security change or performance complaint: Auditing;
- a change too large for one brief: Parallel implementation;
- another session in the repository: Working alongside other sessions;
- a missing project value: Project bindings. An unset binding means the route is unavailable; never invent a default.

- Line 12: Roles
- Line 28: The size threshold
- Line 59: Briefs
- Line 169: Parallel implementation
- Line 202: Visible workers (worker sessions)
- Line 217: Watching a run
- Line 254: Ending a turn
- Line 262: Context handover
- Line 274: Auditing
- Line 349: Scanning wide
- Line 379: Cost discipline
- Line 392: Working alongside other sessions
- Line 403: Project bindings

## Task tracking

The native task list (Claude's task tools, Codex's plan tool) is enough for most work. Nothing mirrors it.
When a ledger is due ("Three levels"): create and register (bind) one dedicated repository Markdown task file at intake, before the first
investigation, brief or dispatch, and update statuses as work changes. Read
[task tracking](references/task-tracking.md) for the helper, format and completion rules.
Before edits bind original decisions with `delivery --input`. Give the independent reviewer one DELIVERY packet
with source and actual scenario evidence. Import its verdict with `delivery --review` before final done.
Keep one row per deliverable; repairs and checks stay in that row until its checks and audit pass,
never a follow-up row and never one row per phase (its "Granularity and update cadence"). A brief's
`TASK: <ledger.md>#<ROW-ID>` line lets the dispatcher update that row.

## Keep work moving

- **Close the resources.** When the work created worktrees, containers, databases, images, clones or large files, the final
  reply carries the report of `scripts/fsa-resource review`. Nothing is removed without the user's `Approve RV<n>`; a worker
  reports what it made and decides nothing.
- Choose a coherent deliverable with observable acceptance criteria, not a quota of files or phases. Reuse the scan,
  evidence, plan and loaded skills until an assumption changes. Once the cause and required behaviour are established and
  a change was asked for, implement; another investigation needs a named open question.
- Enforced write allowlists and project prohibitions still apply: amend the brief before a new path is written. A worker reports the path it needs and continues independent work.
- Audit finished evidence, not moving fragments or pending test runs. Never infer approval or success from a worker event
  or a completion notice.
- Reload native services once per integrated batch, after its checks pass; account for automatic watchers before
  concurrent edits.
- A question for the user blocks only its row and the rows that depend on it. Record it with `fsa-task block --kind user`
  (question, options, recommendation, why the user must decide, the rows it blocks), list it in each progress report, and
  take the next independent row. When the user answers, resolve the blocker and resume; authorized work needs no second
  approval. A new assignment, an unapproved plan, a scope change, a user hold and a destructive action outside the
  approved scope still need the user, for the work they cover.
- Keep the task registration bound to the session's working directory when operating on a second repository.

## In T3

T3 owns the selected lead, dispatch, scheduling, monitoring, retries and completion; FSA's `HANDOFF:` notice starts the
context handover in the same thread. Follow T3's instructions and skip "Outside T3". FSA adds only what T3 cannot know:

- A worker's task names its scope, the skills and project documents to follow, the acceptance criteria, the checks it
  owes and the holds in force. An implementer's task lists its files under `ALLOWED_PATHS:` in the task text itself:
  that list is what lets a worker write a protected path.
- An explicit user choice of model or effort comes first, then the host's routing. `t3_routing.py target TASK` fills only
  what both leave open; `t3_routing.py status` answers `/fsa status`. Report an unavailable choice; never substitute.
- A required review goes to a fresh task. An unavailable reviewer is never a PASS.
- A control lift or narrowing can omit `--request` when `--quote` matches one later user request in this thread. Never
  manufacture a prompt, infer consent, or release a hold on worker evidence.

## Outside T3

FSA runs the workers, so read the guide's Roles before the first dispatch and Watching a run after it.

- `scripts/codex-task.sh investigate|implement <brief>` for scans and implementation; bounded-extractor when Codex is
  unavailable.
- `scripts/fsa-worker run --role test-runner|generic --prompt-file <file>` for long test runs and other labour.
- `bounded-extractor`, `diff-reviewer` and `web-researcher` stay in-process. Run a short focused check batch directly.
- While ledger tasks are open, answer briefly and continue: Ending a turn.
