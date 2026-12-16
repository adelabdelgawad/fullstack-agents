# R116 — Codex implements, Claude scopes/validates/revises

## Outcome
1. Every new session implements through Codex `gpt-6.3-astra` (host default + implementer preset).
2. `fsa-cto spawn --engine codex [--model codex/<slug>]` hands a request to a new Claude lead that scopes it,
   runs Codex in a visible herdr pane, validates the diff against the scope and sends revisions back to Codex.

## Findings (source)
- `scripts/lib/agent_config.py:48` IMPLEMENTER_PRESETS codex -> `gpt-6.1-sol`; `:41` MODEL_CHOICES codex fallback.
- Host `~/.claude/fullstack-agents/agents/default.json`: implementer codex, codex_implement `gpt-6.2-sol`.
  Sessions copy it at start (agent_config.py:3), so new sessions follow; 641 saved session files keep theirs.
- `gpt-6.3-astra` is listed in `~/.codex/models_cache.json` (so it is a valid CTO model key).
- `cto_route.spawn` (cto_route.py:213) starts `cc -n <name>`, writes the card, relays the request. The CTO is
  read-only and cannot write a brief; a bare Codex tab would have no claims, gates, inbox or `fsa-cto report`.
- `codex-task.sh --herdr implement <brief> --cto-model codex/<slug>` already runs a visible Codex pane per run.

## Design for (2)
`--engine codex` keeps today's spawn (card, claim, delivery) and appends a `[CTO engine · codex/<slug>]` note to the
relayed message: the lead writes the brief from the user's words, dispatches it with
`codex-task.sh --herdr implement <brief> --cto-model codex/<slug>`, never edits source itself, audits the diff
against the scope card, re-runs the tests, sends confirmed repairs back to Codex (two retries max), and keeps
deploy/migration/production gates and team-board claims on the Claude side. The card records `engine`.
Default slug = the codex implementer preset.
Enforcement (not edit_budget, which is >= 1 and only gates rs/ts/tsx — team_conf `_posint`, gate `count -lt limit`):
spawn opens the tab with `--env FSA_LEAD_EDITS=none`; `hooks/edit-budget-gate` checks it first, before budget logic,
and refuses every Write/Edit/NotebookEdit inside the repository, any extension, except Markdown under `docs/tasks/`
(briefs, plan, ledger). Paths outside the repo (scratchpad) stay allowed. The Codex run is already exempt
(`FSA_IMPLEMENTER_RUN`). Shell writes are out of scope for the hook; the note tells the lead to use none.
Override only on the user's word: `FSA_SKIP_EDIT_BUDGET=1`. The card records `engine` for status views. `--engine claude` (default) = unchanged behaviour.

## Files
- scripts/lib/agent_config.py (preset + choices)
- scripts/lib/cto_route.py (spawn `--engine/--model`, tab env, note text, card field)
- hooks/edit-budget-gate (+ its test: FSA_LEAD_EDITS=none blocks a .py and a .md outside docs/tasks, allows docs/tasks/*.md)
- agents/lead/cto.md (spawn line), commands/implementer.md (model name)
- tests/codex/test_agent_settings.py, tests/dashboard/test_agent_config_api.py,
  dashboard/src/views/office/agentSettings.test.tsx, tests/codex/test_cto_route.py (new cases)

## Acceptance
1. `agent_config.py implementer codex` on default writes codex_implement `gpt-6.3-astra`.
2. `fsa-cto spawn --engine codex` message carries the note with the resolved model; unknown model refused;
   `--engine claude` message byte-identical to today.
3. pytest tests/codex/test_agent_settings.py tests/codex/test_cto_route.py tests/dashboard/test_agent_config_api.py
   tests/dashboard/test_cto_route.py and the dashboard vitest for agentSettings green.

## Route / deploy class
Implementation by `fsa-cto-model implement codex/gpt-6.3-astra`; Claude audit; `advise claude/claude-opus-5-5`
review. Release = plugin release + marketplace + dashboard 8766 restart under team-board lock, after user approval.
After release: set host default via `agent_config.py implementer codex` (not a hand edit).

## R121 — auto-classify on CTO close (folded in)
Source: `cto_route.cmd_dispatch` and `spawn` already classify `queued`. `cmd_close` (cto_route.py:304) only appends
`request.done`; `request_inbox.oldest_unclassified` (request_inbox.py:273) ignores `_done`, so a request the CTO
answers and closes stays "unclassified" and the stop-guard spends a round asking to classify it.
Fix: `fsa-cto close` first classifies each still-unclassified id (`--as`, default `answer` for a close without
`--dropped`, `cancel` with it; note = `--reason` or "closed by CTO"), then marks it done, in one call. Already
classified requests keep their class. No change to the stop-guard or to other sessions' semantics.
Quality: the CTO's own understanding still comes from `--reason`/`--as`; nothing is skipped, only the extra round.
Files: cto_route.py (cmd_close + parser), agents/lead/cto.md (close line), tests/codex/test_cto_route.py.
Acceptance: closing an unclassified request leaves `oldest_unclassified` None and records class + note;
closing a queued request leaves class `queued`.

## Decided
Existing saved session files: left as they are (user, via CTO).
