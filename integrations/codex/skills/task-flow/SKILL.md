---
name: fullstack-agents-task-flow
description: Run the Codex-led fullstack change flow with a bounded Claude audit and scoped Codex repairs. Use at intake for investigation, planning, implementation, review and validation.
---

# Codex-led task flow

Codex owns investigation, planning, implementation, validation, repairs and the final result. Opus, through Claude, only audits completed changes as an independent bounded read-only auditor.
Read the bundle's `AGENTS.md` for runtime bindings and token discipline.

## Three levels

Pick the level at intake and say it in one line. Where a project rule still says simple, medium or complex, read light,
standard or critical.

| | Light | Standard | Critical |
|---|---|---|---|
| When | Localized, low risk, well understood: wording, styling, docs, config, a small fix with a known cause; any question, lookup or report | Ordinary features, API changes, business logic; a bug whose cause is still open; an escalated investigation | A mistake is costly or hard to undo: authentication, authorization, data integrity, destructive migrations, production infrastructure, sensitive engine behaviour (media, telephony, recovery, process ownership), a genuinely complex architecture change |
| Plan | None | A few lines in the conversation | Written, at most 40 lines: risks, rollback, checks |
| Checks | The closest check of what changed, once | The regression tests of the changed behaviour, one lint and type check | Those plus the tests of every dependent surface and of the failure paths |
| Review | Read your own diff | Self-audit; Claude audit only for a named risk or a project requirement | One Claude audit, then lead verification |

Judge what the change can break, who depends on it and how hard it is to undo. File count, line count, the folder or the
project name never set the level by themselves: a comment in an engine file is light, one line in a permission check is
critical. In doubt take the lower level and name what would raise it, unless the doubt
is about something in the critical row. Raise it when evidence shows more risk
(an unexpected caller, a failed check, a shared contract), for the affected part only; lower it again when the risk is ruled out.

These follow their own trigger, not the level:

- **Tracking**: the native plan tool when there are several steps. The repository ledger only for several dependent units, parallel
  workers, work that must outlive the session, or when the user asks for tracking. Never keep the same task in two stores.
- **Delegation**: for independent units that save time, when the user asks, or for a path the project reserves for an
  implementer. That decides who edits, not the level. Otherwise do the work yourself.
- **Safeguards**: holds, guards, production rules, lane skills, evidence rules and explicit project or user requirements
  apply at every level.

The steps below are the full flow; a level skips what its column drops.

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
2. **Plan** as the level says. A saved plan is approximately 40 lines: outcome, exact files,
   acceptance criteria, minimal checks, risks. Resolve only material ambiguity.
   Existing authorization permits continuing; do not add approval round trips.
3. **Implement.** Edit a coherent change directly; there is no file-count limit,
   and project risk paths and write allowlists win. Use a native Codex role (`spawn_agent` with
   `fork_turns: "none"` and a self-contained brief) or `scripts/worker.py` when
   delegation is authorized and an independent unit improves throughput. Codex workers return evidence; the lead retains
   ownership. Do not dispatch the original Claude-first `codex-task.sh` here. For
   a bare-metal binding, work directly in the existing bound development checkout
   and branch. If an older worktree holds the reviewed change, apply it there
   while preserving existing work; do not create another worktree or merge changes
   into main.
   When a ledger is due, bind original user decisions via `delivery --input` before editing.
   Follow the delivery format in [task tracking](references/task-tracking.md). Preserve IDs on resume and handoff.
4. **Validate** by "Proof and review" below. Run short known checks directly and save their output to a log.
   A `source-ready` unit is finished code with checks owed: run them, accept it only when they pass.
   Serialize checks that share a database, fixtures or a native build target. A read-only investigation needs source
   evidence, not a diff audit.
5. **Claude audit** (critical work, a named risk, or when the project requires it). Audit once per coherent deliverable after required checks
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
7. **Conclude.** With a ledger, import the independent PASS with `delivery --review <handoff.json>` before final done. Include the report of `scripts/fsa-resource review` when the work created resources. State what changed, checks run, audit verdict, and limitations.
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

{{shared: Proof and review}}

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

With a ledger, report every transition with the bundle's CLI:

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

When a ledger is due ("Three levels"), create and register (bind) a dedicated repository Markdown task file at intake,
before the first investigation, brief or dispatch, and update task statuses as work changes.
Use canonical `in_progress` (legacy `running` normalizes to it); progress is not proof of execution.
Four-column task tables remain supported; optional Owner, Activity and Active until columns
report a short agent activity lease. Set owner/activity on assignment/start, renew only during
actual work, and clear `--active-for 0` on worker exit, waiting or shell completion. Active
requires `in_progress`, owner, activity and an unexpired lease; it is not a verified PID.
Do not mark done until required checks and audit are complete. Read
[task tracking](references/task-tracking.md) for the helper, format and completion rules.

{{shared: Keep work moving}}

{{shared: In T3}}

## Outside T3

- Give independent units to available `spawn_agent` workers with disjoint write ownership; a message that does not start
  execution is not a dispatch. The dependency graph and scheduling helpers are in the guide's "Parallel implementation" and
  in [task tracking](references/task-tracking.md).
- While ledger tasks are open, end a turn only as `AGENTS.md`, "Turn ending and continuity", allows.
