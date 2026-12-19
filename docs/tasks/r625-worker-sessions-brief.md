TASK: docs/tasks/r625-worker-sessions.md#W1
GOAL: Delegated labour runs as its own visible session (own herdr tab in the lead's session workspace, own session id, own scope card, own transcript in the dashboard sessions list) instead of an in-process Agent-tool subagent. Read-only helpers (bounded-extractor, diff-reviewer, web-researcher, claude-code-guide, statusline-setup, web-fetch) may stay in-process.
SKILLS: senior-engineer
PLAN: none: the lead wrote the plan inline (STEPS below)
STEPS:
1. NEW plugins/fullstack-agents/scripts/fsa-worker (python3, executable, < 300 lines, functions < 50 lines): `fsa-worker run --role ROLE --prompt-file F [--name SLUG] [--model M] [--cwd DIR] [--headless]`.
   - ROLE = a stem of agents/lead/*.md except fullstack-agent and cto, or `generic` (no role body, tools Read Grep Glob, model sonnet). Unknown role -> exit 2. Read `tools:` (comma list) and `model:` by extending scripts/lib/slash_commands.py `_frontmatter(path, keys=("name", "description"))` with a keys parameter (existing callers unchanged); body = text after the closing `---`. --model overrides; frontmatter model `inherit` or absent -> no --model flag. --name must match [a-z0-9][a-z0-9-]{1,40} (exit 2 otherwise). --cwd defaults to the current directory; outside a git repo use the cwd itself as root.
   - Session id = uuid4; run id = `worker-<UTC %Y%m%d%H%M%S>-<6 hex>`; registry = runs_dir.runs_dir(<git root of cwd>) (scripts/lib/runs_dir.py). Files: <id>.prompt.md, <id>.runner.sh, <id>.log, <id>.result.md, <id>.result.json {id, role, session_id, model, cwd, pane, exit, started, ended}.
   - Engine argv: env FSA_WORKER_CLAUDE (a path, for tests) else claude_cli.argv(); then -p --model M --session-id SID --setting-sources project,local --strict-mcp-config --permission-mode dontAsk --output-format stream-json --verbose --tools <tools> --allowedTools <tools> --disallowedTools Agent Task, plus --append-system-prompt <body> unless generic. Runner: same BASH_DEFAULT_TIMEOUT_MS/BASH_MAX_TIMEOUT_MS exports as codex-task.sh's claude runner, cd cwd, stdin = prompt file, 2>&1 | tee log. Result = `.result` of the last {"type":"result"} JSON line of the log -> result.md.
   - Quote every path in runner and `pane run` strings with shlex.quote. Runner first lines export FSA_RUN_ID=<id> FSA_ROLE=worker.
   - Visible when HERDR_ENV=1, HERDR_PANE_ID set, FSA_WORKER_VISIBLE != 0 and not --headless: pane = `bash -c '. "$0"; herdr_worker_pane "$1" "$2"' <lib/herdr-grid.sh> CWD "<role> <name>"`, then `herdr pane run PANE "bash RUNNER; echo \$? > STATUS"`, poll STATUS (<registry>/<id>.exit) every 2 s; if `herdr pane get PANE` fails (tab closed) treat as exit 1. Wrap the run in try/finally so worker_cards.finish always runs (also on KeyboardInterrupt/SIGTERM: install a SIGTERM handler raising SystemExit). The pane stays open after the run (the user watches it; the lead closes it). Pane creation failure -> one stderr warning, run headless. Headless = subprocess.run(["bash", runner]).
   - Card: worker_cards.start(...) once the pane is known (headless: right before the runner), worker_cards.finish(sid) after.
   - stdout at the end: one line `session_id=… run=… pane=… exit=… log=… result=…`, then the result text. Exit code = engine exit.
2. NEW scripts/lib/worker_cards.py: start(session_id, cwd, role, scope, run, pane="", name="") writes via scope_cards.write {session_id, name, cwd, repository (git toplevel), host, branch, scope: "worker <role>: <scope first line, 200 chars>", draft: False, paths: [], source: "worker", role: "worker", worker_role: role, started_by: $CLAUDE_CODE_SESSION_ID or $CLAUDE_SESSION_ID or "", run, pane, state: "active", requests: [], last_active}; finish(session_id) sets state "done" and last_active. Default name: "<role>-<run id tail>".
3. NEW hooks/worker-gate (bash; source lib.sh, json_fields like hooks/scan-gate) registered in hooks/hooks.json PreToolUse matcher "Agent|Task" as the first hook. exit 0 for subagent_type in: fullstack-agents:bounded-extractor, fullstack-agents:diff-reviewer, fullstack-agents:web-researcher, claude-code-guide, statusline-setup, web-fetch; for FSA_INPROCESS_AGENTS=1; for `.claude/fsa-team.conf` worker_sessions=off (team_conf get, rc 3 -> refuse_bad_conf exit 2, like scan-gate). Everything else (empty = general-purpose, Explore, Plan, claude, fork, fullstack-agents:test-runner, any other) -> exit 2 with a stderr message naming: `<plugin>/scripts/fsa-worker run --role test-runner|generic|… --prompt-file <file>` (Bash run_in_background) for test runs and generic labour; `<plugin>/scripts/codex-task.sh investigate|implement <brief>` for scans and edits; the read-only types that stay in-process; the override (only on the user's word).
4. scripts/lib/team_conf.py: key worker_sessions, same _onoff validator as scan_gate.
5. scripts/codex-task.sh: herdr mode is the default when HERDR_ENV=1, HERDR_PANE_ID set and FSA_WORKER_VISIBLE != 0; new first-arg flag `--headless` forces headless; `--herdr` keeps its meaning (error outside herdr). Update the usage line. Both runner heredocs (claude, codex, grok) export FSA_RUN_ID and FSA_ROLE=implementer in their first lines so pane runs carry the run marker (liveness/cancel find them). When herdr was only defaulted and herdr_worker_pane fails (herdr_pane still empty after run_in_herdr_pane), warn on stderr and run headless; any other failure keeps its exit code (never run the engine twice). In herdr mode the wait loop also ends with exit 1 when `herdr pane get` fails, and on_cancel's `liveness signal` covers the pane engine. Worker card: worker_cards.start after the run record (key: engine_sid for claude, else run id; role = "implementer-<mode>", scope = brief stem, run id, pane after it exists), finish after engine exit. Start the card once the pane is known (inside run_in_herdr_pane after creation; headless before setsid). Call through `python3 -I "$here/lib/worker_cards.py" start|finish …` (add a tiny argv CLI to worker_cards.py), failures ignored.
6. scripts/lib/cto_route.py `_routable`: also false when card.get("role") == "worker".
7. Drop HERDR_ENV and HERDR_PANE_ID from the inherited env in tests/codex/dispatch_support.py, tests/codex/test_stash_guard.py and tests/codex/test_integration.py (pane tests set them explicitly).
8. Gate default: worker_sessions is ON when the key is absent (this is the requested behaviour).
ALLOWED_PATHS:
plugins/fullstack-agents/scripts/fsa-worker
plugins/fullstack-agents/scripts/lib/worker_cards.py
plugins/fullstack-agents/scripts/lib/slash_commands.py
plugins/fullstack-agents/hooks/worker-gate
plugins/fullstack-agents/hooks/worker-gate.test.sh
plugins/fullstack-agents/hooks/hooks.json
plugins/fullstack-agents/scripts/lib/team_conf.py
plugins/fullstack-agents/scripts/codex-task.sh
plugins/fullstack-agents/scripts/lib/cto_route.py
tests/codex/dispatch_support.py
tests/codex/test_stash_guard.py
tests/codex/test_integration.py
tests/codex/test_worker_sessions.py
tests/dashboard/test_cto_route.py

PATTERN: hook battery like hooks/scan-gate.test.sh; python tests = unittest like tests/codex/test_pane_cleanup.py (fake `herdr` on PATH, FSA_SCOPES_DIR and FSA_CODEX_RUNS_DIR in a temp dir, fake engine via FSA_WORKER_CLAUDE printing a stream-json result line).
ACCEPTANCE:
1. bash plugins/fullstack-agents/hooks/worker-gate.test.sh: refuses general-purpose, empty type, Explore, Plan, fork, fullstack-agents:test-runner; allows the six read-only types; FSA_INPROCESS_AGENTS=1 and worker_sessions=off allow; a bad conf value blocks.
2. python3 -m unittest discover -s tests/codex -p 'test_worker_sessions.py': headless run writes a card (role worker, state done at the end), result.md holds the fake result, stdout carries session_id and the result; herdr run creates a tab in the session-named workspace via the fake herdr; unknown role and bad --name exit 2; a fake engine that fails still leaves the card state done; runner exports FSA_RUN_ID; herdr pane-create failure falls back to headless with a warning and runs the engine once; codex-task.sh defaults to herdr when HERDR_ENV=1 and honours --headless.
The hook refusal message names fsa-worker and codex-task.sh; hooks.json lists worker-gate first under Agent|Task.
3. tests/dashboard/test_cto_route.py gains a case: a live worker card is never routed to.
BUILD: bash -n plugins/fullstack-agents/scripts/codex-task.sh plugins/fullstack-agents/hooks/worker-gate && python3 -m py_compile plugins/fullstack-agents/scripts/fsa-worker plugins/fullstack-agents/scripts/lib/worker_cards.py plugins/fullstack-agents/scripts/lib/slash_commands.py
FORBIDDEN: any other path (docs, skills, agents are the lead's); git stash/commit/add; other behaviour changes to codex-task.sh; running test suites (the lead runs them).
