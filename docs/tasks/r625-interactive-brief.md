TASK: docs/tasks/r625-worker-sessions.md#W2
GOAL: Inside herdr, implementer and worker runs open the normal interactive claude or codex CLI in their tab (the user watches and can type into it), not `claude -p` / `codex exec`. The dispatcher detects the end of the turn from the session file and takes the result from the final message. Headless (`-p`/`exec`) stays for runs outside herdr, `--headless`, and the grok engine.
SKILLS: senior-engineer
PLAN: none: the lead wrote the plan inline (STEPS below)
STEPS:
1. scripts/extract-result.py logic: move the fenced-JSON parse into a function `parse(text) -> dict|None` (keep main() behaviour) in NEW scripts/lib/result_fence.py; extract-result.py imports it. Read the real file: scripts/lib/extract-result.py.
2. NEW scripts/lib/interactive_run.py, CLI `wait --engine claude|codex --root R --run ID --since EPOCH --status FILE --pane P --log LOG [--session SID] [--json OUT | --text OUT]`, polls every 2 s:
   - claude: transcript = first match of <base>/projects/*/<SID>.jsonl (bases as cto_usage._bases()). Finished turn = the last `assistant` entry has message.stop_reason == "end_turn" and no later `user` entry; final text = that entry's text blocks joined.
   - codex: rollout = newest <CODEX_HOME or ~/.codex>/sessions/**/rollout-*.jsonl with mtime >= since whose session_meta payload.cwd == R and whose text contains the run id; session id = session_meta payload.id. Finished = last event_msg payload.type task_complete after the last task_started; final text = payload.last_agent_message.
   - --json: result_fence.parse(final text); None -> keep waiting (the agent may be asking the user). --text: write the final text.
   - On a result: copy the session file to LOG, print `session_id=<id>`, exit 0. STATUS file appears first (CLI exited) -> exit its int (non-zero; 0 -> 1). `herdr pane get P` fails -> exit 1. Functions < 50 lines; no timeout (the lead's watchdog owns stalls).
3. scripts/codex-task.sh, herdr mode only, engines claude and codex (grok unchanged):
   - result_contract() also applies to these interactive runs (fenced JSON), so the prompt carries it.
   - claude runner: same args minus `-p`, `--output-format stream-json`, `--verbose`, `--json-schema`; prompt passed as the final positional argument `"$(cat <prompt>)"`; no stdin redirect, no tee (stdout must stay a TTY).
   - codex runner: `codex -C <root> -m <model> -s <sandbox> -a never<add_dirs> --disable plugins<codex_docs> "$(cat <prompt>)"`, no tee, no -o.
   - Prompt > 120000 bytes -> warn and use the headless runner.
   - run_in_herdr_pane: after `pane run`, call `python3 -I "$here/lib/interactive_run.py" wait …` with --json "$last", --session "$engine_sid" for claude, --since the dispatch epoch; its session_id becomes engine_sid for codex; its exit code is the run's exit code; `echo` the code into "$runs/$id.engine_exit`. The session stays open after the result (the pane is closed on release as today).
   - The existing post-run steps (touched paths, stash check on $log, result.json) work unchanged on the copied log.
4. scripts/fsa-worker: when visible, run the role as interactive `claude` (same flags minus -p/stream-json/verbose, prompt as positional) and use interactive_run wait --text <result.md>; headless path unchanged.
5. Tests: extend tests/codex/test_worker_sessions.py: fake `claude`/`codex` executables that write a transcript/rollout (claude: projects/<enc>/<sid>.jsonl under CLAUDE_CONFIG_DIR; codex: CODEX_HOME/sessions/2026/12/19/rollout-x.jsonl) with a final message, then sleep; assert the dispatcher returns exit 0 with result.json from the fenced JSON, engine_session_id set for codex, the runner has no `-p`/`exec`; a final message without JSON plus a later one with JSON returns only after the second; CLI exit without result -> non-zero. Unit tests for result_fence.parse.
ALLOWED_PATHS:
plugins/fullstack-agents/scripts/lib/result_fence.py
plugins/fullstack-agents/scripts/lib/extract-result.py
plugins/fullstack-agents/scripts/lib/interactive_run.py
plugins/fullstack-agents/scripts/codex-task.sh
plugins/fullstack-agents/scripts/fsa-worker
tests/codex/test_worker_sessions.py
tests/codex/test_interactive_run.py

PATTERN: tests/codex/test_worker_sessions.py and tests/codex/test_pane_cleanup.py (fake herdr whose `pane run` executes the command in the background).
ACCEPTANCE:
1. python3 -m unittest discover -s tests/codex -p 'test_worker_sessions.py' and -p 'test_interactive_run.py' pass with the cases in step 5.
2. Headless dispatch is byte-identical in its runner for every engine (a test compares the headless claude runner args still contain -p and stream-json).
BUILD: bash -n plugins/fullstack-agents/scripts/codex-task.sh && python3 -m py_compile plugins/fullstack-agents/scripts/fsa-worker plugins/fullstack-agents/scripts/lib/interactive_run.py plugins/fullstack-agents/scripts/lib/result_fence.py
FORBIDDEN: any other path; git stash/commit/add; changing headless or grok behaviour; running test suites (the lead runs them).
