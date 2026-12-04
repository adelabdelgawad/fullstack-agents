# Plan: build task tracking on Claude Code's built-in task list

Status: phases 1-3 implemented 2026-12-04 (mirror, stop-guard, done gate, `/clear` carry-over); phase 4 named lists and phase 5 deletion not done — see §8. Owner document for the change once approved: `docs/TASK_LIFECYCLE_DESIGN.md`
(this plan amends it; nothing here is implemented yet).

## 1. Why

Our task tracking is a custom Markdown ledger: 5,331 lines across 16 modules in `scripts/lib/` (`task_*.py`,
`stop_guard.py`, `request_inbox.py`), plus a 369-line reference the model must follow
(`skills/task-flow/references/task-tracking.md`). 19 commits touched it since 2026-09-01, 5 of them fixes. The model
edits a Markdown table through a CLI, so every step costs a Bash call and a parse, and every parse rule is a bug
surface (latest: placeholder dashboard cards reporting "Invalid task session id", fixed in `4957510`).

Claude Code ships its own task list (TaskCreate / TaskUpdate / TaskList / TaskGet). The model calls it natively,
Claude Code renders it, and it survives compaction. We should use it for what it does well and keep our code only
for what it lacks.

## 2. What the built-in list gives us (verified)

Source: Claude Code docs (code.claude.com/docs/en: interactive-mode, hooks, env-vars, agent-teams,
agent-sdk/todo-tracking), names cross-checked in the installed 2.1.336 binary.

| Capability | Fact |
|---|---|
| Statuses | `pending`, `in_progress`, `completed`; `deleted` removes a task |
| Dependencies | a task can depend on others and shows blocked until they finish (TaskUpdate) |
| Persistence | written under `~/.claude/tasks/<list>/`; persists across compaction; restored on resume |
| Sharing | `CLAUDE_CODE_TASK_LIST_ID=<name>` makes sessions share one named list |
| Hooks | `TaskCreated` and `TaskCompleted`; both receive `task_id`, `task_subject`, `task_description`; exit 2 / `decision: "block"` cancels creation or keeps the task open |
| Availability | on by default only for older models; **Opus 5.5 needs `CLAUDE_CODE_ENABLE_TODO_TOOLS=1`** (this session has no task tools) |

**Not documented (must be measured, §4 phase 0):** the on-disk file format; whether `/clear` keeps the list; whether
PreToolUse/PostToolUse fire on TaskUpdate with its input; whether a plain subagent shares the parent's list; any
owner or metadata field. Rule that follows: **we never read or write `~/.claude/tasks` files directly.** We observe
the list only through hooks.

## 2a. Phase 0 results (2026-12-04, Claude Code 2.1.336, Haiku; scratch repo, plugin hooks disabled)

Verdict: **GO**, with the design changes marked ★ in §3.

| Question | Observed |
|---|---|
| Status changes visible to hooks? | **Yes.** PreToolUse/PostToolUse fire on TaskCreate, TaskUpdate, TaskList with `tool_input`. PostToolUse of TaskUpdate carries `statusChange: {from, to}` and `success`; TaskCreate returns `{task: {id, subject, description}}`; TaskList returns the full list (`id, subject, status, blockedBy`). |
| `TaskCompleted` block | Works: exit 2 kept the task `pending`; the model got the hook's text as the tool error. `TaskCompleted` fires **before** the update lands, and fires again for a blocked attempt — PostToolUse `success:false` is the truth, not `TaskCompleted`. |
| Dependencies | `addBlockedBy` stored as `blocks`/`blockedBy` in the task file; TaskList hides blockers that are already completed. |
| On-disk format | `<list>/<n>.json` = `{id, subject, description, status, blocks, blockedBy}`, plus `.lock`. No owner/metadata field. Headless runs use `<full session id>/`; interactive runs use `session-<first 8 of the original session id>/`. Still undocumented: not a supported interface. |
| `--resume` | List intact (headless). |
| `/compact` | List intact; SessionStart `source=compact`, same session id. |
| `/clear` | List **carried over**: the new session (new id) gets `session-<new8>/.session-list` naming the original list. Hooks after the clear report the **new** session id; no payload carries a list id. (This is what the 186 `.session-list` files on this host are.) |
| `CLAUDE_CODE_TASK_LIST_ID` | Two separate headless sessions shared one list (create in one, list and update in the other). |
| Subagents | A general-purpose subagent did **not** get the task tools. Only the lead can update tasks. |
| Tool loading | Interactive: the task tools are deferred, so the model loads them with ToolSearch once per session. |
| Not tested | `deleted` status; teammates (agent teams); Opus/Sonnet behaviour (Haiku only); Codex (out of scope). |

## 3. Target design

1. **The model tracks work with the built-in tools.** One task per deliverable, same granularity rule as today.
   Plugin `settings.json` sets `CLAUDE_CODE_ENABLE_TODO_TOOLS=1`.
2. **A hook mirror is our only reader.** ★ PostToolUse on `TaskCreate|TaskUpdate|TaskList` is the single writer
   (successful results only; a TaskList result replaces the whole mirror, which self-heals any missed event) into
   `~/.local/state/fullstack-agents/tasks/mirror/<session_id>.json`: id, subject, description, status, blockedBy,
   updated. `TaskCreated`/`TaskCompleted` are not mirror writers. The dashboard and the stop-guard read this mirror
   instead of parsing Markdown.
   ★ `/clear` gives a new session id over the same list: the SessionStart `source=clear` hook copies the mirror of
   the session it replaces to the new id; the SessionEnd `reason=clear` hook (already wired in `task_lifecycle.py`)
   records the old id keyed by the Claude process, as park does today for ledgers with open rows.
   ★ Implementer subagents have no task tools: the lead owns every status change, as it owns ledger rows today.
3. **The done gate moves into `TaskCompleted`.** For a task with a recorded acceptance spec, the hook runs the
   existing `task_evidence` check and blocks completion with the missing evidence as the message. This replaces the
   model calling `fsa-task accept/check/verify` by hand.
4. **Cross-session continuity uses a named list.** A full-path task starts sessions with
   `CLAUDE_CODE_TASK_LIST_ID=<repo>-<task-slug>`, so a handover or resume reopens the same list. This replaces
   park/adopt and the candidate scan.
5. **The repository keeps a thin Markdown record** for what must outlive a machine or be read by Codex: goal,
   checkpoint, blockers, acceptance specs. It is generated from the mirror at checkpoint time, not edited row by row.
6. **Codex is unchanged.** Codex has no built-in list; `plugins/fullstack-agents-codex/scripts/tasks.py` keeps the
   Markdown ledger until a later decision.

## 4. Phases

| Phase | Work | Exit check |
|---|---|---|
| 0. Spike — **done 2026-12-04, GO (§2a)** | In a scratch repo with `CLAUDE_CODE_ENABLE_TODO_TOOLS=1`: log every hook payload for create/update/complete; test `/clear`, `--resume`, compaction, a subagent, two sessions sharing `CLAUDE_CODE_TASK_LIST_ID`; confirm a `TaskCompleted` block keeps the task open. | Written answers to every "not documented" item in §2. **Go/no-go gate:** without a reliable update signal (status changes other than completion), stop here. |
| 1. Mirror + dashboard | New `task_mirror.py` (hook writer, atomic JSON, one file per session); dashboard reads the mirror first and falls back to the ledger. | Dashboard tests for mirror cards; a live session's tasks show on 8766. |
| 2. Stop-guard on the mirror | `stop_guard.py` counts open tasks from the mirror; ledger path kept only for v2 ledgers. | Existing stop-guard tests pass, plus mirror cases. |
| 3. Done gate | `TaskCompleted` hook calls `task_evidence` for tasks with a spec; `task-tracking.md` rewritten to "use TaskCreate/TaskUpdate; specs via `fsa-task accept`". | Completing a task without evidence is blocked in a live session. |
| 4. Continuity | Named lists for full-path tasks; checkpoint generated from the mirror; `HANDOFF RESUME` plan carries the list id instead of `fsa-task adopt`. | A `/clear` handover resumes with the same tasks visible. |
| 5. Retire | Delete what the new path replaces (below) after one release with both paths live and no fallbacks hit in the dashboard log. | Line count and test suite green; design doc updated. |

## 5. What stays, what goes

| Module (lines) | Fate |
|---|---|
| `task_tracking.py` (826), `task_format.py` (61), `task_rules.py` (131) | Shrink to the thin record writer + mirror reader |
| `task_lifecycle.py` (415), `task_recovery.py` (395), `task_candidates.py` (136), `task_ownership.py` (207) | Replaced by named lists and the mirror; delete in phase 5 |
| `task_evidence.py` (776), `task_evidence_cli.py` (86), `task_brief.py` (192) | Keep; called from the `TaskCompleted` hook |
| `task_blockers.py` (471), `task_checkpoint.py` (298), `task_revisions.py` (206) | Keep; the built-in list has no typed blockers, checkpoints or dispatch revisions |
| `task_controls.py` (463), `request_inbox.py` (251) | Keep; not task tracking (pause/approval/deploy-hold, prompt inbox) |
| `stop_guard.py` (407) | Keep; source switches to the mirror |

Expected removal: about 1,150 lines of the most bug-prone code (parsing, ownership, park/adopt), and the model stops
spending a Bash call per status change.

## 6. Risks

- **Undocumented internals can change.** Mitigation: hooks only, never the files; phase 0 results recorded with the
  Claude Code version; the ledger fallback stays until phase 5.
- **Tools off by default for current models.** If Anthropic removes `CLAUDE_CODE_ENABLE_TODO_TOOLS`, the mirror is
  empty; the dashboard must show "built-in tasks unavailable", not an error.
- **Two sources of truth during phases 1–4.** The mirror wins for sessions that created built-in tasks; a session uses
  one or the other, never both.
- **Codex and Claude diverge.** Accepted for now; Codex keeps the ledger.

## 7. Decisions needed from the user

1. ~~Approve phase 0~~ — approved and run 2026-12-04; result GO.
2. ~~Codex stays on the Markdown ledger~~ — agreed 2026-12-04.
3. Approve phase 1 (mirror + dashboard).

## 8. Outcome (2026-12-04)

Built: `scripts/lib/task_mirror.py` (PostToolUse writer, `/clear` carry-over, `TaskCompleted` gate), the `task-mirror`
hook, stop-guard and dashboard fallback to the mirror when no ledger is bound, and the task-tracking reference section
"Built-in task list". Record of the work: `docs/tasks/builtin-tasks.md`.

Not built, by decision:
- **Phase 4 named lists.** Continuity of the built-in list across `/clear` is covered by the mirror carry-over; a
  handover across sessions still runs `fsa-task adopt`, because checkpoints, approvals and blockers live in the ledger.
- **Phase 5 deletion.** Park/adopt/recovery/candidates/ownership still serve ledgers, and every evidence spec, blocker
  and checkpoint lives in ledger Markdown (`task_evidence.py` EVID block). Nothing in §5 marked "delete" can go until
  those move. Codex stays on the Markdown ledger.
