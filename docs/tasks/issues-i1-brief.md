GOAL: Mid-work prompts the lead classifies `queued` (new independent work, not a fix or amendment of the running task) become per-session Issues that the agent actually works: each Issue is the prompt the user sent plus the lead's understanding of it, owned by the receiving session, carried over on /clear and adopt, and the stop guard holds the turn when the current task is finished and an owned Issue is still open. Today `queued` drops `open` to False (request_inbox.py OPEN_CLASSES:105) and nothing resurfaces it: UCM has 54 such requests never done.
TASK: docs/tasks/issues.md#I1
PLAN: none: lead plan below
DOCUMENT: docs/TASK_LIFECYCLE_DESIGN.md §15 (request inbox, coordination log) and §16 (built-in task mirror, /clear carry-over)
SITES/STEPS:
1. request_inbox.py: derive Issues in _fold (no new store; new event types only). An Issue is a request with class `queued`. Fields: id, text (the prompt), understanding (the classify note), status open|in_progress|done|dropped, owner (latest `request.owner` event's `to`, else the receiving session), received_session, at, done_at. `in_progress` = a `request.started` event or linked rows; done/dropped from `request.done`. Supplementary/correction/other classes never become Issues. Legacy queued requests (no note): understanding = "" and every display falls back to "(no understanding recorded)"; linked-but-not-done legacy requests are in_progress; owner stays the receiving session (claimable).
2. `fsa-task request classify --as queued` refuses an empty `--note` ("state your understanding of the prompt with --note"). New actions: `request start --id R` (appends request.started; refuses a non-queued or closed request), `request claim --id R [--to SESSION]` (appends request.owner from→to; default to = the calling session), `request list --issues [--session S] [--all]` (open+in_progress by default; --all adds done/dropped). Public function `issues(cwd) -> list[dict]` with the fields of step 1, for the dashboard.
3. Carry-over: all ownership transfers compute and append under `coordination_log.locked`, with `from` = the current owner, so a repeat or a race is a no-op. On /clear: task_mirror.session_end writes its handoff file when the session has mirror data OR owns open/in_progress Issues (today only mirror data, task_mirror.py:160); session_start transfers the old session's open Issues to the new session (best effort inside the existing 300 s handoff window; document that). `fsa-task adopt --from X` transfers X's open Issues to the adopting session.
4. stop_guard.py: new `_issue_hold(session_id, cwd, state, path, message, engine, approved)`, called in decide() AFTER the `if excluded_rows is None: return None` release and only when the ledger (and, for Claude, the mirror fallback) has no open rows; it returns None when `_releases(message, engine, approved)` is true (closing question, Waiting on:, Paused:), when state["paused"], or when the session's ledger state is blocked/waiting_user. Oldest owned open Issue → "start issue R83 (\"<understanding, 80 chars>\") with `fsa-task request start --id R83`, or close it with `fsa-task request done --id R83 [--dropped --reason ...]`"; owned in_progress Issue → "finish issue R83: `fsa-task request done --id R83` when its work is done". Counters `issue_blocks`/`issue_signature` capped at MAX_BLOCKS, saved like request_blocks, and reset in record_prompt (stop_guard.py:125) so a new prompt re-arms the hold. Same behaviour for engine codex (bundle shares the module). FSA_STOP_GUARD=off disables it.
5. SessionStart coordination line: pass session_id into _coordination_notice (task_lifecycle.py:361 and its caller); add "N open issue(s) for this session: R83 …" and "M open issue(s) owned by other sessions: `fsa-task request list --issues --all`, take one with `fsa-task request claim`". No liveness check here (the dashboard owns liveness). Keep the line short.
6. Docs: TASK_LIFECYCLE_DESIGN.md new §17 "Issues" (model, commands, carry-over, stop hold, limits); skills/task-flow/references/task-tracking.md: `queued` = new independent work, `--note` states your understanding, start/claim/done commands.
ALLOWED_PATHS:
plugins/fullstack-agents/scripts/lib/request_inbox.py
plugins/fullstack-agents/scripts/lib/stop_guard.py
plugins/fullstack-agents/scripts/lib/task_lifecycle.py
plugins/fullstack-agents/scripts/lib/task_tracking.py
plugins/fullstack-agents/scripts/lib/task_mirror.py
tests/dashboard/test_request_inbox.py
tests/dashboard/test_issues.py
tests/codex/test_issues_codex.py
docs/TASK_LIFECYCLE_DESIGN.md
plugins/fullstack-agents/skills/task-flow/references/task-tracking.md

BASELINE: python3 -m unittest discover -s tests/dashboard green (743 OK) and tests/codex (254 OK) at 765addf.
PATTERN: tests follow tests/dashboard/test_request_inbox.py (temporary FSA_TASKS_DIR, coordination_log appends); state isolation per tests/dashboard/test_state_isolation.py.
ACCEPTANCE:
1. Issue model, commands, locked carry-over, stop hold (release on pause/question, re-arm on new prompt, codex engine) — check: python3 -m unittest tests.dashboard.test_issues tests.dashboard.test_request_inbox tests.codex.test_issues_codex expect: OK
2. No regression — check: python3 -m unittest discover -s tests/dashboard -t . && python3 -m unittest discover -s tests/codex -t . expect: OK
3. Stop hold fires only with no open ledger rows, respects MAX_BLOCKS and FSA_STOP_GUARD=off, names the understanding — review: lead diff
KIND: code
SCOPE_WHY: request inbox + stop guard own the lifecycle of captured prompts
DEPENDS: plugins/fullstack-agents/scripts/lib/coordination_log.py, hooks/session-end, hooks/session-task
BUILD: python3 -m unittest discover -s tests/dashboard -t . && python3 -m unittest discover -s tests/codex -t .
SKILLS: senior-engineer
FORBIDDEN: rewriting or deleting coordination-log events; a new storage file; changing hooks.json; touching the dashboard (fsa-dashboard, dashboard/); git commands that write.
