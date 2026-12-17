TASK: docs/tasks/r257-defaults.md#T2
GOAL: Repair capture_answer (retry 1 of 2). A repeated CTO answer must be recorded once per AskUserQuestion call, not swallowed by the text replay check.
PLAN: none: lead-written steps below
STEPS:
1. plugins/fullstack-agents/scripts/lib/request_inbox.py `capture()` (~line 178): `_replay(events, capped, moment)` treats any >=40-char text equal to a request of the last 30 min as a duplicate. Answer captures must skip `_replay`; `_duplicate` (same session + host_id) still dedupes a repeated hook delivery. Pass this as an explicit keyword (e.g. `capture(hook, replay=True)`; `capture_answer` calls it with `replay=False`), not by string-sniffing inside capture. Normal prompts keep today's behaviour.
2. `capture_answer` (~line 138): a list answer (multi-select) becomes its string items joined with ", "; skip empty lists; other non-string values stay skipped.
3. plugins/fullstack-agents/hooks/cto-answer: wrap `request_inbox.capture_answer(hook)` in `try/except Exception: pass` so the async hook never prints a traceback or exits non-zero (as cto_results.main does for `ask --hook`).
4. tests/dashboard/test_request_inbox.py, next to `test_answer_is_one_unclassified_request_only_in_cto_folder` (line 103, PATTERN): (a) the same Q/A under tool_use_id "tool1" then "tool2" records two `request.received` events with different ids; (b) a list answer `["A", "B"]` yields text ending `A: A, B`; (c) a normal prompt replayed under a new prompt_id within the window is still a duplicate (reuse the existing replay test if one exists; do not weaken it).

ALLOWED_PATHS:
plugins/fullstack-agents/scripts/lib/request_inbox.py
plugins/fullstack-agents/hooks/cto-answer
tests/dashboard/test_request_inbox.py

AUTHORITATIVE: docs/CTO_ROUTER_DESIGN.md; AGENTS.md.
KNOWN-RED: none known.
ACCEPTANCE:
1. `python3 -m unittest tests.dashboard.test_request_inbox` passes.
2. `bash -n plugins/fullstack-agents/hooks/cto-answer` exits 0; the file stays executable.
3. `echo '{}' | FSA_CTO_ASK=on plugins/fullstack-agents/hooks/cto-answer; echo $?` prints 0 and no traceback.
BUILD: python3 -m unittest tests.dashboard.test_request_inbox
FORBIDDEN: any other path, version bumps, git commands that change state, the Codex bundle (the lead rebuilds it).
