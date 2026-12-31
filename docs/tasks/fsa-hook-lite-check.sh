#!/usr/bin/env bash
# Targeted checks for the 3.137.0 hook change, run with the calling shell's FSA and T3 variables cleared.
set -uo pipefail
C=(env -i HOME="$HOME" PATH="$PATH" LANG=C.UTF-8 USER="${USER:-}" TERM=dumb PYTHONDONTWRITEBYTECODE=1)
rc=0
for t in edit-budget-gate lib plugin-repin team-guard worker-gate run-owner-gate; do
    "${C[@]}" bash "plugins/fullstack-agents/hooks/$t.test.sh" >/dev/null 2>&1 && echo "ok $t" || { echo "FAIL $t"; rc=1; }
done
for t in codex/test_{command_guard,plugin_manifest,bundle_current,integration,session_context,context_budget,worker_sessions,web_researcher,team_conf,dispatch,skill_listing} \
         core/test_{deploy_hold,stop_guard_transcript,task_controls,control_regressions,worker_mode,task_ownership,permission_words,route_check,task_workflow,escalated_investigation,delivery,task_evidence,fsa_sessions_hygiene}; do
    "${C[@]}" python3 -m unittest discover -s "tests/$(dirname "$t")" -p "$(basename "$t").py" 2>&1 | tail -4 | grep -qx 'OK.*' && echo "ok $t" || { echo "FAIL $t"; rc=1; }
done
[ "$rc" = 0 ] && echo "ALL TARGETED CHECKS PASSED"
exit "$rc"
