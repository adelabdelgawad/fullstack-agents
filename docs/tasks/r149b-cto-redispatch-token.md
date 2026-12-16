# R149b: a repeat CTO dispatch to the same session keeps its delivery token

Goal: `fsa-cto spawn` delivered R149 to session S with token T1 (cto.sent seq 756); `fsa-cto dispatch` of the same
request to S then called `cto_delivery.prepare` again, which minted T2 (seq 761). That prompt never arrived, so S's
report with T1 was refused ("Caller does not match this CTO delivery": `cto_results.submit` compares against the
latest cto.sent token). A repeat delivery of one open request to the same session must keep the token S holds.

PLAN: none: one-function change plus tests, cause verified by the lead in the coordination log

STEPS:
1. Write the failing test first in `tests/dashboard/test_cto_route.py` (reuse `dispatch_live`, `self.cli`, `live()`):
   dispatch the same request twice to SID_A; both messages carry the same `[delivery <token>]`, and a report with
   the first token succeeds (PATTERN: `test_context_clear_handoff_in_same_pane_can_report_and_ask`). Also cover:
   after a `cto.result` is saved for the previous dispatch, a repeat dispatch mints a NEW token; a dispatch to a
   different session (SID_B) mints a new token; a different dispatcher mints a new token. Run it, see it fail.
2. `plugins/fullstack-agents/scripts/lib/cto_delivery.py` `prepare`: under `log.locked(root())`, read events; find
   the last `cto.sent` for `rid`. If it exists, its `session == target`, its `dispatcher == dispatcher`, and no
   `cto.result` has `dispatch == that seq`, reuse its token; otherwise mint as today. Always append the new
   `cto.sent` (with `log.append_locked`) so `pane` stays current and the dispatch seq advances; only the token is
   reused. Keep `prepare`'s signature and return format. Function under 30 lines.
3. `docs/CTO_ROUTER_DESIGN.md` §4.4: one bullet: a repeat delivery of an open, unreported request to the same
   session reuses its delivery token.

ALLOWED_PATHS:
- plugins/fullstack-agents/scripts/lib/cto_delivery.py
- tests/dashboard/test_cto_route.py
- docs/CTO_ROUTER_DESIGN.md

Known-red baseline: none (44 tests OK in test_cto_route + test_cto_session).
ACCEPTANCE:
1. New tests fail before step 2 and pass after.
2. `python3 -m unittest tests.dashboard.test_cto_route tests.dashboard.test_cto_session tests.dashboard.test_cto_board`
   passes.
BUILD: python3 -m unittest tests.dashboard.test_cto_route tests.dashboard.test_cto_session tests.dashboard.test_cto_board
Forbidden: changing cto_results (submit/assignment/worker_pane/caller), cto_route spawn/dispatch, receipt(); touching
other paths; reading or writing ~/.local/share or ~/.local/state.
