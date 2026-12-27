# A real CTO: one chat that routes work to scoped sessions

> **Retired in the simplified FSA (R4321).** The code this page describes is removed; the page is kept as history.

Status: **approved by the user 2026-12-10 (request R292); decisions in §6 settled. Build U1 → U2a → U2b → U2c.** Ledger: [tasks/cto-router.md](tasks/cto-router.md) (D1 design, U1 task
list, U2 router). Written 2026-12-10. Labels: **[V]** verified in this repository or on this host, **[W]** public source
(URL in §7), **[P]** proposal.

## 1. Problem

- The Office "CTO" is a view, not an agent. Its Chat (`AssistChat mode="cto"`, `dashboard/src/views/OfficeView.tsx:381`)
  is a session picker: the user still chooses the session and types to it. [V]
- Its Tasks tab (`dashboard/src/views/office/CtoTasks.tsx`) groups rows by status and reads only each session's
  ledger and built-in todos (`sessionTodos`, `dashboard/src/lib/taskStatus.ts:50`). Requests (`R<n>`) that never got a
  ledger row, such as "explain X", are invisible, and nothing says which session owns which scope. [V]
- So the user keeps a mental map of nine sessions and asks each one separately what it is doing.

## 2. What the well-known systems do (summary of §7)

| Practice | Who does it | What we take |
|---|---|---|
| One manager owns the conversation; specialists are tools it calls | OpenAI Agents SDK "manager" (agents-as-tools), LangGraph supervisor, Devin managed Devins | The CTO is the user's single entry point; sessions answer the CTO, the CTO answers the user |
| The user may still talk to any worker directly | Claude Code agent teams, Devin (each child has its own link) | Sessions stay normal herdr tabs; talking to one directly keeps working |
| Route by a short descriptor per worker | Claude Code subagent `description`, OpenAI handoff descriptions, CrewAI roles, MetaGPT role profiles | Every session gets a one-paragraph **scope card** |
| Follow-ups go to the worker that owns the work | Composio agent-orchestrator (CI and review comments go "back to the worker that owns the branch") | Same scope → same session, never a second session on the same files |
| Ask when the target is ambiguous | Claude Code cross-session messaging ("asks you which one you mean") | Low-confidence routes ask the user with 2–3 named choices |
| Manager must not do the work | Claude Code agent teams lists "the lead starts implementing tasks itself" as a failure mode | The CTO has no edit rights on project code |
| Task ledger + progress ledger with stall count | Magentic-One (re-plans when "stall count > 2"), Paperclip tickets, Claude Code shared task list | One board grouped by session; stalls surface as "needs you" |
| A mention is not an assignment; one assignee per task | Paperclip ("A mention alone does not assign work"; "single assignee and execution locks") | A request is assigned to exactly one session, recorded in the request log |
| Lanes by what needs the human | Composio ("Working, Needs you, In review, Ready to merge") | "Needs you" is the first group on the board |
| Start small, cost scales per agent | Anthropic research system (~15× tokens), OpenAI ("start with one agent"), agent teams ("3–5 teammates") | Spawning is a deliberate decision with a cap; reuse beats spawn |
| Peer messages are not user consent | Claude Code cross-session messaging | Approvals (deploy, delete, production) still need the user's words, carried verbatim with a request id |

Not adopted: in-process agent teams (one team per session, teammates are not herdr panes, not restored by `/resume`
[W]); ruflo-style "queen" swarms (no documented routing method [W]).

## 3. Building blocks that already exist [V]

| Need | Existing piece |
|---|---|
| Find running sessions by name | Claude Code `ListAgents` (this host lists all 9 peer sessions with names and state) |
| Send work to one, get told when it is idle | Claude Code `SendMessage` (with an idle notice [W]) |
| Start a new named session in a herdr tab | `fsa-dashboard` `session.create` → `herdr tab create` + `cc -n <name>` (`start_session`, `fsa-dashboard:491`); `herdr agent prompt/wait/read` |
| Assign a request to a session | `fsa-task request claim --id R<n> --to <session>` (`request_inbox.py`) |
| Scope per session | `team-board claim --scope` exists but is per repository and rarely filled |
| Office placement | Sessions already become offices; the team of a card comes from its name (`DEFAULT_OFFICE_TEAMS`) |

## 4. Proposed design [P]

### 4.1 The CTO is a real Claude Code session

- A herdr tab named `cto`, started once per host (`cc -n cto`) from the dashboard ("Start CTO") or by hand, with its
  working directory in a plugin-owned folder, not inside any project. It loads a new **`cto` role** (an agent definition
  in this plugin): it may read every project, run `fsa-task`/`team-board`/`herdr`, `ListAgents`, `SendMessage`; it may
  **not** edit project files (enforced by the existing write guard with an empty allow-list).
- The Office CTO Chat sends to this session instead of opening a picker. The picker stays as "talk to a session
  directly".

### 4.2 Scope cards

- One JSON card per session in `~/.local/state/fullstack-agents/scopes/<session-id>.json` (keyed by id: a hook always
  knows the id, not always the name; `fsa-task scope show --name` finds a card by name): name, host, repository,
  branch/worktree, one-paragraph scope, key paths, open request ids, ledger path, last active, state (active / idle /
  done / archived).
- Written by the CTO when it creates a session, refreshed by the session itself at intake through a SessionStart/Stop
  hook (`fsa-task scope set --text …`), so cards for sessions the user starts by hand exist too. A hand-started session
  with no card gets a draft card the CTO writes from its ledger titles and request notes, marked "draft".

### 4.3 Routing a message

For each user message the CTO:

1. Records it as a request in **its own** log (it already happens: every prompt becomes `R<n>`).
2. Splits it if it holds several jobs (the peer's 13-item list shows messages mix scopes).
3. Scores each job against every active card: same repository and overlapping paths or entities weigh most, then
   scope text, then recent requests. Writes the decision with the reason (`route.json` beside the request).
4. Decides:
   - **one clear match** → `SendMessage` to that session with the user's verbatim words, `CTO-R<n>` and the reason;
   - **no match** → create a session: herdr tab named after the scope (e.g. `ucm-templates`), correct repository and
     worktree per that project's binding, first prompt = the job + `CTO-R<n>`; write its card;
   - **two or more plausible, or a match whose session is busy on a different job** → ask the user once with the
     named choices (including "new session"). The user's pick is remembered as a routing example on the card.
   - **a question about state** ("what's running?", "status of templates") → the CTO answers from cards, ledgers and
     request logs without disturbing any session.
5. Claims the request for the target (`request claim --to`) so the board shows one owner.

### 4.4 Results and questions coming back

- When the same dispatcher resends an open, unreported request to the same session, it reuses the delivery token.
- Workers pinned to an older release delegate `fsa-cto report` and `fsa-cto ask` to the newest installed release.
- The receiving session works as today. When it goes idle the CTO gets the notice, reads the session's last reply and
  relays a short summary to the user in the CTO chat, with a link that opens the session in Office/herdr.
- A session that waits on the user ("Waiting on: you – …") is shown in **Needs you**; the user can answer in the CTO
  chat (relayed verbatim) or jump to the session.
- The CTO selects the user's answer and the blocker it answers. Run
  `fsa-cto relay --request R<n> --reason "<why>" --blocker <session>:B<n> [--note "<context>"]`.
  Only the CTO session can run `relay --blocker` or `relay --flush`.
  A newer queued answer replaces the older one for the same blocker in the same session.
  A pane with status `idle` or `done` receives the answer immediately. A pane with status `working` or
  `unknown` queues it. Run `fsa-cto relay --flush` when the pane becomes `idle` or `done`; the CTO's Stop hook
  also flushes (from the real CTO pane only). A handover in the same pane (the queued session is gone, the pane runs
  one new session outside the CTO folder whose scope name, when both are known, matches) re-targets the answer
  to the new session (`cto.retargeted`), which owns the adopted blocker. Any other change (pane moved, pane gone,
  a differently named session) makes the delivery stale. A stale answer is never dropped: the flush exits non-zero
  with the action, the CTO's Stop hook blocks once while one is stale, and `fsa-cto close` / `request done` refuse a
  request with a queued or stale answer. It clears only when the same request's answer to that blocker is sent by
  pane, or the request is closed `--dropped --reason`. A failed prompt invalidates its token and, during a flush,
  leaves the answer queued for the next flush.
- The worker records origin `cto:R<n>` as usual. For blocker evidence it also checks the latest unused pane
  token for that request and session, takes the blocker from the CTO delivery log and compares SHA-256 hashes of
  the complete whitespace-normalized verbatim block and CTO request text. Truncated answers fail verification.
  The optional CTO note follows the inbox paragraph and approves nothing.
- Use `fsa-task resolve --id B<n> --request R<m>` with the worker's local request ID only while the capturing
  session owns it and only for the named user blocker created before the CTO received the answer. A peer
  SendMessage never counts. Neither peer messages nor relays qualify for `--quote`. Deploys, production data
  changes and other gated actions keep their own gates.
- Periodic check (R417): the CTO creates a session cron (`*/10 * * * *`, prompt starting `[fsa-cto tick]`, which the
  request log ignores in the CTO folder) and runs `fsa-cto tick` on each fire. The tick flushes queued answers as
  above, lists stale relays, and flags each open dispatched request whose session is `finished_without_report`
  (pane idle or done), `stalled` (pane working, transcript silent for `FSA_CTO_STALL_S`, default 600 s), `gone`
  (no session in the assigned or handed-over pane) or `reported` (close it). It sends workers nothing but queued
  answers; the CTO decides whom to ask. The cron lives only in the CTO session and is re-created on each start.

### 4.5 One board: tasks grouped by session (unit U1)

Replace the CTO Tasks tab with groups **by session**, each with its scope line, in this order:

1. **Needs you** (any session waiting on the user, with the question),
2. then one section per session: open requests (`R<n>`, including explanation-only requests) and ledger rows,
   unfinished first; finished collapsed,
3. done sessions collapsed at the bottom. A status filter keeps the old by-status view.

This is the peer's hand-made list, produced from data, on every host.

### 4.6 Herdr and Office

- New sessions are ordinary herdr tabs in the project's workspace, named after the scope, so they show in herdr and
  become Office offices with no extra work (the dashboard already maps panes to sessions).
- The CTO's office shows its live routing decisions ("R301 → ucm-templates: same entity `templates`").

### 4.7 Limits

- Spawn cap per host (default 6 live sessions started by the CTO, `FSA_CTO_MAX_SESSIONS`); above it the CTO asks
  which idle session to retire.
- The CTO never closes a session or archives a card on its own; it proposes it.
- Stall rule (from Magentic-One): a routed request with no ledger/transcript change for 30 min shows as stalled under
  Needs you; the CTO does not resend on its own.

### 4.8 Peer CTOs on linked hosts (R297, approved 2026-12-10)

Each linked host (a dashboard node, `nodes.py`) runs its own CTO; another host's CTO shows on the Office floor as that
host's contact (U3). This CTO reaches it with `fsa-cto peer` (`scripts/lib/cto_peer.py`), through the linked
dashboard and the token stored in this host's node registry. No new endpoint is needed:

- `peer list`: the registry's nodes.
- `peer send --node <id>`: `POST /api/cto/start` on the node (idempotent: starts its CTO when not running, returns
  its pane), then `POST /api/herdr/send` with kind `prompt`. The text is wrapped as
  `[Peer CTO request from host <name>]`: the peer records it as a request in its own folder, but it is never its
  user's words and approves nothing (gated actions keep the peer user's gate).
- `peer read --node <id>`: `GET /api/herdr/screen?source=recent` on that pane, tail only. The answer comes back by
  pull, so the peer needs no link back to this host.

A node whose dashboard predates `/api/cto/start` answers 403; `peer` reports that it needs 3.126 or later.

## 5. Units and acceptance

| Unit | Deliverable | Acceptance |
|---|---|---|
| U1 | Tasks tab grouped by session with open requests and a Needs-you group | Dashboard test: a session with one request and no ledger shows the request under its session; a waiting session shows first; status filter shows the old grouping. Checked live on port 8766 |
| U2a | Scope cards: `fsa-task scope` command + hook refresh + draft cards | Unit tests for write/read/draft; cards appear for the 9 running sessions |
| U2b | `cto` role, start command, Office CTO Chat sends to it | Starting it creates a herdr tab `cto`; a message typed in Office reaches it |
| U2c | Routing, spawn, relay, consent record | Scripted cases: clear match → SendMessage to that session; no match → new herdr tab + card; ambiguous → question; status question answered without messaging; relayed request recorded with `cto:R<n>` source |

Order: U1 first (useful alone), then U2a → U2b → U2c. Deploy class: plugin release + dashboard restart on 8766.

## 6. Decisions (settled 2026-12-10, R292: "approved, go with your suggestions for all 3")

1. The CTO creates a new session on its own when no card matches; it asks only when routing is ambiguous.
2. Spawn cap: 6 live CTO-started sessions per host (`FSA_CTO_MAX_SESSIONS`, default 6).
3. A relayed message counts as the user's words in the target session when it carries the user's verbatim text and a
   `cto:R<n>` id the target verifies read-only in the CTO's request log. Gated actions keep their own gates.

## 7. Sources

Claude Code agent teams https://code.claude.com/docs/en/agent-teams · cross-session messaging
https://code.claude.com/docs/en/cross-session-messaging · subagents https://code.claude.com/docs/en/sub-agents ·
Anthropic multi-agent research system https://www.anthropic.com/engineering/multi-agent-research-system · OpenAI Agents
SDK https://openai.github.io/openai-agents-python/multi_agent/ and https://openai.github.io/openai-agents-python/handoffs/ ·
LangGraph supervisor https://github.com/langchain-ai/langgraph-supervisor-py · CrewAI
https://docs.crewai.com/en/learn/hierarchical-process · Magentic-One
https://www.microsoft.com/en-us/research/articles/magentic-one-a-generalist-multi-agent-system-for-solving-complex-tasks/ ·
MetaGPT https://arxiv.org/abs/2308.00352 · ChatDev https://github.com/OpenBMB/ChatDev · Devin
https://cognition.com/blog/devin-can-now-manage-devins · Composio agent-orchestrator
https://github.com/ComposioHQ/agent-orchestrator · Paperclip https://github.com/paperclipai/paperclip · Claude Squad
https://github.com/smtg-ai/claude-squad · Conductor https://www.conductor.build/docs/ · Copilot coding agent
https://docs.github.com/en/copilot/concepts/agents/coding-agent/about-coding-agent

Quotes from Anthropic's research post, OpenAI orchestration and Devin settings come from fetch summaries and were not
checked against the full pages.
