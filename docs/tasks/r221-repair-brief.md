GOAL: Repair round 1 for cto:R221: two small fixes in the Codex bundle drift test. Keep everything else in the tree.
TASK: docs/tasks/r221-codex-request-ownership.md#CO-1
PLAN: none: lead-verified review findings, steps below
1. tests/codex/test_bundle_current.py `files()` (:15): skip any path whose parts include "__pycache__" or ".ruff_cache"
   (the same names build.py:170 and :279 filter), so a local lint run cannot fail the drift check.
2. Same file, failure message: build.py refuses a non-empty destination (build.py:165), so say
   "rm -rf plugins/fullstack-agents-codex && python3 integrations/codex/scripts/build.py plugins/fullstack-agents-codex".
ALLOWED_PATHS:
tests/codex/test_bundle_current.py

KNOWN-RED BASELINE: none; test_bundle_current passes now.
ACCEPTANCE:
1. test_bundle_current passes.
BUILD: cd tests/codex && python3 -m unittest test_bundle_current
FORBIDDEN: no other files, no commits, no git stash.
