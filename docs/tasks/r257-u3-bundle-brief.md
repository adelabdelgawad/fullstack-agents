TASK: docs/tasks/r257-defaults.md#T3
GOAL: Release prep for 3.127.19: bump the version and rebuild the Codex bundle so it carries the uncommitted U1/U2 changes (defaults, CTO fixes, cto-answer hook, run-scope comm fix). Same shape as commits fed53d8 (rebuild) and 2cbdc36 (bump).
PLAN: none: lead-written steps below
STEPS:
1. Set "version" to "3.127.19" in plugins/fullstack-agents/.claude-plugin/plugin.json and in the fullstack-agents entry of .claude-plugin/marketplace.json (they read 3.127.18 now). Change nothing else in those files.
2. From the repository root: `rm -rf plugins/fullstack-agents-codex && python3 integrations/codex/scripts/build.py plugins/fullstack-agents-codex`. build.py takes the bundle version from the source plugin.json, so .codex-plugin/plugin.json and inventory.json follow step 1.
3. Do not hand-edit any generated bundle file. If the build fails, report the failing lines and stop.

ALLOWED_PATHS:
.claude-plugin/marketplace.json
plugins/fullstack-agents/.claude-plugin/plugin.json
plugins/fullstack-agents-codex/

AUTHORITATIVE: AGENTS.md; integrations/codex/scripts/build.py.
KNOWN-RED: none known.
ACCEPTANCE:
1. `python3 -m pytest tests/codex/test_bundle_current.py -q` passes.
2. `grep -rn '"version"' .claude-plugin/marketplace.json plugins/fullstack-agents/.claude-plugin/plugin.json plugins/fullstack-agents-codex/.codex-plugin/plugin.json` shows 3.127.19 for fullstack-agents in each; `grep -n 3.127.19 plugins/fullstack-agents-codex/inventory.json` prints a line if inventory carries a version.
3. `grep -rln 'cto-answer\|LC_ALL=C comm' plugins/fullstack-agents-codex` lists the rebuilt copies where the source ships them.
BUILD: python3 -m pytest tests/codex/test_bundle_current.py -q
FORBIDDEN: any path outside ALLOWED_PATHS, editing source files under plugins/fullstack-agents/ other than plugin.json, git commands that change state.
