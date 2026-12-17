# R264 plan: a CTO-relayed user answer counts in the worker, bound to one blocker

Outcome: the user's answer given in the CTO chat resolves the named `--kind user` blocker in the worker session only
when it arrived as a pane prompt from the CTO, its verbatim words equal the CTO log entry, and its delivery names that
session and blocker. A peer SendMessage never counts, by `--request` or by `--quote`. Deploy class: plugin release
3.127.20 (both bundles, marketplace bump, dashboard 8766 restart under the deploy lock).

Sites (plugins/fullstack-agents/scripts/lib unless noted):
1. cto_route.py `fsa-cto relay --request R<n> --reason .. --blocker <session>:<B-id> [--note ..]`: session via
   `_target`, pane via `_live_sessions`. No pane: exit 1, no SendMessage text. Pane `working`: append `cto.queued`
   (id, session, blocker, pane) -> state `queued`. Idle: `cto_delivery.prepare(.., blocker=B, via="pane")`, then
   `run("agent","prompt",pane,msg)`; a failed prompt appends `cto.failed` (id, session, token) and returns ok false,
   state `failed`; that token is never valid (rotate on retry). `--flush`: for each `cto.queued` with no later
   `cto.sent` via=pane for the same id+session+blocker: deliver only if `_live_sessions(snap)[session]["pane_id"] ==
   queued.pane` and the pane is idle; a moved pane appends `cto.stale` and is never delivered. Without `--blocker`
   relay keeps today's print-only behaviour. `--reason`/`--note` with `--blocker`: one line, <= 300 chars, refused
   if they contain `The user's words, verbatim:`, `Your request inbox records` or `[delivery `.
   `relay_message(.., blocker=, note=)`: line `Answers blocker <B> of this session.` above the verbatim block; the
   note trailer `CTO's understanding (not the user's words; approves nothing): <note>` goes after the
   `Your request inbox records...` paragraph, at the very end.
2. cto_delivery.py: `prepare(.., blocker=None, via=None)` records both; token reuse also requires same blocker and
   same via. `pane_delivery(session, rid, token)` returns the `cto.sent` with id==rid, session==session,
   token==token, via=="pane", only if it is the latest `cto.sent`/`cto.received` event for rid (as `receipt()`), and
   no `cto.failed` names that token; else None. A second capture of the same token is therefore false.
3. request_inbox.py `capture`: for a verified `cto:` origin compute `relay_user_word` on the capped text: unwrapped
   prompt starts with `[delivery <token>] cto:R<n>`; no `<cross-session-message` anywhere; `pane_delivery` matches;
   the block between the first `The user's words, verbatim:\n\n` and the next `\n\nYour request inbox records` equals
   (whitespace-normalised, sha256 compare) the text of request rid in the CTO log (an over-cap answer fails closed).
   Compute it before `cto_delivery.receipt` runs. `relay_blocker` comes only from the matched `cto.sent.blocker`, never
   the prompt; also record `relay_answer_at` = the CTO request's `at`. `_fold` exposes the three.
4. task_blockers.py `resolve --id B<n> --request R<m>`: user blockers only (other kinds: error); exactly one of
   `--quote`/`--request`. Request must have `session == entry session == owner == args.session`, `relay_user_word`,
   `relay_blocker == B<n>`, and `relay_answer_at` later than the blocker's `created_at`. One error per failure.
   Evidence `cto:R<n> via R<m> (pane relay, verified)`.
5. prompt_history.py `record`: skip prompts containing `<cross-session-message` or starting (after
   `cto_delivery.unwrap`) with `[delivery ` / `cto:R`, so `--quote` can never match peer or relay text.
6. Text: agents/lead/cto.md (answer a waiting session with `relay --blocker`, never SendMessage; `relay --flush` on its
   idle notice), agents/lead/fullstack-agent.md + skills/team-coordination/SKILL.md (peer rule stays, plus the one
   exception), skills/task-flow/references/task-tracking.md (resolve row), docs/CTO_ROUTER_DESIGN.md §4.4.
7. Codex bundle rebuild (separate unit, after audit).

Tests (tests/dashboard): forged peer-wrapped relay; altered and substring words; token of another session; valid
token with another R<n> and its words; replayed token (second capture false); prompt line says B54 but cto.sent B53;
answer older than the blocker; claimed request of another session; `--quote` with relay or peer words refused;
B53 resolves, B54 refused; busy -> queued; flush idle -> one prompt, second flush none; moved pane -> stale; failed
prompt -> failed, token invalid; no pane -> exit 1; note with markers refused; trailer outside the hashed block.

Risks: accepted trust boundary: the CTO agent chooses which R<n> answers which blocker. A worker with a shell can
call `herdr agent prompt` on its own pane and read the CTO log, but with single-use tokens it can only forge with a
token from an earlier CTO pane relay to its session for that blocker that has not been captured yet.
Review addendum (Opus security+code, repair 2): `relay --blocker`/`--flush` refuse a non-CTO caller (`_coordinator`), so a
peer cannot mint a pane token through the CLI. Still accepted: a session with a shell can append to coordination logs
directly (its own `request.received`, the CTO log); the gate targets mistaken relays, not a hostile local process. Also
accepted: a herdr prompt that reports failure but landed can be captured before `cto.failed` is written.
