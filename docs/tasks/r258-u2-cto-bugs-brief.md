TASK: docs/tasks/r257-defaults.md#T2
GOAL: Fix three reproduced CTO-flow bugs and one snapshot-compare bug; one regression test each, failing before the fix.
PLAN: none: lead-written steps below
STEPS:
1. Report after routing closed the request (seen: R247, `request.done` at seq 1290 right after `cto.sent` 1289). plugins/fullstack-agents/scripts/lib/cto_results.py `assignment()` raises "No open CTO assignment" whenever `entry["_done"] is not None`. Change: a request closed with `dropped=False` stays reportable while its current `cto.sent` exists; a `dropped=True` close (withdrawn) still refuses. Class must still be "queued".
2. A later report supersedes an earlier one (seen: R245, "A different completion report is already recorded"). In `assignment()` return the newest `cto.result` for the current dispatch, not the first. In `submit()`: same text as the newest report -> today's idempotent path (re-notify only if not notified); different text -> append a new `cto.result` (history kept, every report stays in the log) and notify the dispatcher. `read()` returns the newest. `fsa-cto result R<n>` output may add `"reports": <count>`.
3. Spawn after an AskUserQuestion go-ahead (`fsa-cto spawn` refuses "Request R<n> must be an open queued issue": answers create no request and the last request is closed). Add a PostToolUse hook on `AskUserQuestion` (hooks/hooks.json, `async: true`, new script hooks/cto-answer modelled on hooks/cto-ask, honouring FSA_CTO_ASK=off) that calls a new `request_inbox.capture_answer(hook)`: only when `_in_cto_folder(hook["cwd"])`, build text `Answer to the CTO's question:\nQ: <question>\nA: <answer>` per question (answers from `tool_response["answers"]`, else `tool_input["answers"]`; dict question->answer), then reuse `capture()` with `prompt=<that text>` and `prompt_id="answer:" + tool_use_id`. The answer becomes a normal unclassified request the CTO can classify queued and spawn/dispatch. No other session's folder is touched.
4. plugins/fullstack-agents/scripts/lib/run-scope.sh `run_touched`: snapshots are sorted in the user's locale and GNU comm then reports "input is not in sorted order", ending codex-task.sh with no STATUS line (reproduced on ~/.codex/fsa-runs/implement-20261217-083931-3881853.{pre,post}.txt). Compare as `LC_ALL=C comm` over `LC_ALL=C sort` of each input (process substitution) so old and new snapshots both work.
5. Tests (PATTERN: tests/dashboard/test_cto_route.py:342 `test_report_only_notifies_dispatcher_once_no_payload_or_approval` and :370): (a) dispatch, then `cmd_close`, then report succeeds; a `--dropped` close still refuses; (b) a second report with different text is saved, notified, `read()` returns it, both `cto.result` events stay; (c) in tests/dashboard/test_request_inbox.py: capture_answer in the CTO folder records one request whose text holds Q and A, a repeat hook is a duplicate, outside the CTO folder records nothing; (d) a session-isolation regression: after `transfer_issues(cwd, A, C)`, a CTO-routed request owned by third session B is not transferred, not listed for C, and C's classify/done refuse without --any-session; (e) a shell test for run_touched with lines `x a-b` / `x a_b` / `x aB` in pre and post (pattern: plugins/fullstack-agents/scripts/lib/run-scope.test.sh).
ALLOWED_PATHS:
plugins/fullstack-agents/scripts/lib/cto_results.py
plugins/fullstack-agents/scripts/lib/request_inbox.py
plugins/fullstack-agents/hooks/hooks.json
plugins/fullstack-agents/hooks/cto-answer
plugins/fullstack-agents/scripts/lib/run-scope.sh
plugins/fullstack-agents/scripts/lib/run-scope.test.sh
tests/dashboard/test_cto_route.py
tests/dashboard/test_request_inbox.py

AUTHORITATIVE: docs/CTO_ROUTER_DESIGN.md (sections on reports and requests); AGENTS.md.
KNOWN-RED: none known.
ACCEPTANCE:
1. `python3 -m py_compile plugins/fullstack-agents/scripts/lib/cto_results.py plugins/fullstack-agents/scripts/lib/request_inbox.py` exits 0.
2. `bash -n plugins/fullstack-agents/hooks/cto-answer plugins/fullstack-agents/scripts/lib/run-scope.sh` exits 0; hooks/cto-answer is executable.
3. `python3 -c 'import json;json.load(open("plugins/fullstack-agents/hooks/hooks.json"))'` exits 0.
BUILD: python3 -m py_compile plugins/fullstack-agents/scripts/lib/cto_results.py plugins/fullstack-agents/scripts/lib/request_inbox.py && bash -n plugins/fullstack-agents/scripts/lib/run-scope.sh
FORBIDDEN: editing plugins/fullstack-agents-codex/, version bumps, git commands that change state, weakening the caller/token checks in submit(), any path not listed.
