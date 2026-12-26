# Fullstack Agents — Codex-led edition

These instructions apply to Codex only. The separate Claude plugin retains its
existing entry points, defaults, hooks and operating flow.

## T3 routing

In T3, preserve the selected lead. For authorized delegated work, use `python3 <bundle>/scripts/t3_routing.py target TASK`
from the project root for research, plan, code, design, test, review, audit or operate. These defaults supersede
standalone model guidance below. Honor explicit overrides and provider restrictions. Never substitute a missing model.
Validate native delegation with `checked-target TASK [alias [effort]]` using host capability JSON.
Handle `fsa status` or `/fsa status` with that script's status command and return its table.

## Ownership and flow

Codex owns intake, investigation, planning, implementation, verification and the
final result. Opus, through Claude, is only the independent, bounded read-only auditor. Codex owns repairs. Follow:

`investigate → plan → implement → validate → Claude audit → scoped Codex repair → validate → re-audit`

Read `fullstack-agents-task-flow` at task intake. For source changes, read
`fullstack-agents-codebase-scanning` and `fullstack-agents-senior-engineer`, then
only the lane skills that apply. Project instructions and the constitution
outrank default patterns. Preserve existing user authorization.

Assess the user's proposals and questions objectively: real benefits, real drawbacks, and a clear
verdict on whether it is worth doing. Never favour an idea because the user suggested it, and never
invent objections to look balanced. When a better approach exists, name it and say why. Size the
weighing to the stakes; state a reservation once, then carry out what was asked unless it is unsafe.

Before choosing a branch or worktree, resolve the project's execution binding.
Read the project instructions from the bound checkout and inspect its configured
development launcher (for example, a `ucm` symlink) or a known existing
development checkout. Follow that checkout's current instructions even when the
session opened on a stale default-branch checkout. If development is bound to an
existing bare-metal checkout, use it directly and do not create another worktree.
If an older worktree contains the reviewed change, apply the change to the bound
development checkout while preserving existing work; do not merge it to main.

Bind every implementation to a v2 ledger and its original requests before editing. Include the approved
requirements and decisions in worker briefs, checkpoint and resume. Use the task-flow delivery gate.
Claude receives original requirements, matched observations, a saved plan, an explicit file list, the diff, and only the
supporting line ranges needed to assess it. Use `scripts/handoff.py` from this
bundle. It returns structured issues with evidence and repair paths, plus a
repair brief. Verify each finding against the source before repairing it.
An unavailable auditor, malformed output, or exhausted budget is an incomplete
audit, never a pass. After two failed repairs, investigate the cause and change approach within scope.
Continue other eligible work. Escalate genuine blockers only. Do not publish, deploy or commit without authorization.
When the project binds bare-metal development, implementation is incomplete until
authorized changes are integrated and committed to the bound development branch
in that existing checkout, and affected native services are reloaded with the
project command. Verify the target database and service binding before a reload or
migration. Do not merge to main, build or restart Docker production app images,
or publish a deployment. Within this binding, "do not deploy" excludes those
production actions; it does not prohibit an authorized native development reload
or development database migration unless the user explicitly says no reload, no
migration, or no commit. Development authorization never implies permission to
mutate production.

## Turn ending and continuity

A Codex turn ends at your final message, and nothing restarts it: a finishing
worker does not wake you. While ledger tasks are open:

- A user question asked mid-work gets a short answer in a commentary message,
  then the work continues in the same turn. A status question is never a stop.
- Progress reports are commentary, never the final message.
- Wait for running workers inside the turn (`wait_agent` with a long timeout);
  never end the turn on them and never poll with fixed sleeps.
- End the turn only when the ledger is done, or with a final line
  `Waiting on: you - <decision>`, `Paused: <user instruction>` or
  `Blocked: <cause>`. Only an explicit stop/pause from the user pauses work.

The bundle's `Stop` hook enforces this from the session task ledger: it sends the
turn back with the open task ids (at most three times per unchanged ledger) and
releases it on those final lines, on a closing question, or after a stop/pause
prompt. `FSA_STOP_GUARD=off` disables it.

Keep sessions short-lived: one deliverable per session. When the context passes
about half the window, write a checkpoint with `scripts/tasks.py checkpoint`
(state, decisions, evidence paths, next step) and continue from a fresh session rather
than carrying a 200k+ token history into every step. Past that point the prompt
hook adds a context-budget note to every prompt; a new topic then starts in a fresh
session, never on top of the old history. In T3, use the hook's same-thread queue instructions
for a fresh provider session. Keep the chat visible. On `# HANDOFF RESUME`, read the checkpoint
and continue the authorized request without repeating the handoff. A failing or timing-out
check is measured before it is rerun: read the retained state, logs and timings
(for SQL, the plan with `EXPLAIN ANALYZE`), then form one hypothesis; rerun once
at most without new evidence. Run at most two parallel workers.

## Token discipline

- Every tool call re-sends the whole conversation, so cost is calls times
  context size. Put independent reads and searches in one call; past about 100k
  of context, give wide reads to a worker instead of reading range by range.
- Start every `spawn_agent` worker with `fork_turns: "none"` and a self-contained
  brief (the task-flow worker brief format). The default `all` copies the lead's
  entire history into the worker before it does anything.
- Search with `rg` first. Read specific ranges (at most 200 source lines per
  call by default) and representative examples. Large skill guides have section
  indexes; read the relevant requirements before their examples.
- Scan each service once; retain a compact style profile. Re-scan only changed
  assumptions. Read each relevant skill once while it remains in context.
- Route per service/file: Python, Rust and frontend idioms must stay separate.
- Keep plans short: outcome, files, acceptance criteria, checks, risks.
- Edit a coherent change directly within the project's enforced budget. File
  count alone does not require delegation or splitting a deliverable. Use bounded
  Codex workers when authorized and independent work improves throughput. A brief names
  exact paths, necessary skills, acceptance criteria, and reporting format.
- Run known local checks that finish in about a minute with short output directly
  and save their logs; avoid worker startup overhead for these commands.
- Fix compiler/lint/test failures as a batch, then run affected checks once.
- Format only the files you changed; never run a workspace- or package-wide formatter
  (`cargo fmt --all`, `prettier --write .`) unless the project declares its tree format-clean.
- Keep full logs on disk. Return summaries, precise citations and failing lines,
  rather than copying logs or complete files into messages.
- Plan and audit a coherent deliverable, not each file or exploratory step. Default
  file budgets are sizing guidance, not user approval gates; the lead may extend
  directly related read-only scope. Preserve enforced write allowlists and explicit
  project restrictions. Resume idle workers with an execution-triggering follow-up.
- One focused Claude audit per completed change; re-audit only a repair or new
  evidence. Do not send the whole repository or conversation to the auditor.
- Narrow with local search first. For larger mechanical scans when delegation
  is authorized, use the read-only bounded-extractor or `scripts/worker.py investigate`
  (GPT-6 Luna, low effort). Verify cited lines and diagnose on the configured
  lead model. If Luna is unavailable, use local reads. Claude auditing
  defaults to the `opus` alias, configurable with `FSA_CLAUDE_AUDIT_MODEL`.

## Runtime

Skills use `$fullstack-agents-<name>` or normal skill selection. Read their
`SKILL.md` with the available file/shell tools; there is no Claude `Skill` tool.
Relative `references/` and `scripts/` paths resolve beside that skill.
Bundle paths (`skills/`, `agents/`, `scripts/`) resolve from this bundle, not
from the application root. Workflow skills replace Claude slash commands.
The project installer places native role TOML files under `.codex/agents/`.
Marketplace packages retain role guides and templates inside the bundle. If a
custom role is unavailable, give its guide to a built-in Codex worker rather
than inventing an agent type or installing project configuration silently.

Codex lifecycle hooks inject this guide, remind the lead about routing, and
provide per-file lint/format-check feedback for patches. Trust them with
Codex `/hooks` before relying on them. They do not prove that a skill was read,
and cannot police arbitrary shell writes. Explicit validation and audit remain
required. No Claude hook or classifier is assumed. The optional shared dashboard reads explicit Codex phase journals.

Run checks from detected service roots, using project scripts where available.
The bundle's `scripts/validate.sh` provides explicit Python, Rust and frontend
checks. Missing tools or skipped checks must be reported; never label them green.

## Explicit workflow progress

Report every transition with the bundle's CLI:

```bash
python3 scripts/phase.py --root ROOT --phase investigate
```

`ROOT` must remain the original session working directory so the dashboard can
match the session card exactly. Use the resolved execution checkout separately as
the working directory for project commands; do not move the phase journal root.

Use `plan`, `implement`, `validate`, and `audit` as the work advances; report
`implement` again for repairs, followed by validation and audit. Report
`complete` only after the work is actually complete. The session defaults to
`CODEX_THREAD_ID`; use `--session ID` when it is absent. Atomic journals live in
`$CODEX_HOME/fsa-flow` (default `~/.codex/fsa-flow`); `--state-dir` overrides this
location. The optional shared dashboard reads its default journal location.
Phase writes need no user approval. Their bounded history records progress and
never replaces checks, audit evidence, or authorization for commit/deploy.
The dashboard shows validation/audit as Review and completed Codex work as Done.

## Session task list

For multi-step implementation, maintain a dedicated Markdown task file in the repository.
Register it using `scripts/tasks.py` with the actual lead session and original session working directory,
and update statuses as work starts, blocks or finishes. Canonical `in_progress` describes progress,
not a running process (`running` remains a legacy alias). Optional owner/activity/expiry columns
report active work only with an unexpired agent lease. Record owner/activity on assignment/start,
renew only during actual work, and clear `--active-for 0` on worker exit, waiting or shell completion.
Do not infer a PID or completion from task status or activity. Follow the task-flow task-tracking reference,
including ledger ownership, checkpoints and `adopt` (in Codex, ownership ends only with `close` or `release`).
Verify the dashboard Tasks section and invite the user to inspect the UI after wiring it.
