TASK: docs/tasks/r264-relayed-approval.md#T3
GOAL: Release prep for 3.127.20: bump the version and rebuild the Codex bundle so it carries the uncommitted R264 changes (pane-delivered, blocker-bound CTO relay). Same shape as the 3.127.19 release prep (docs/tasks/r257-u3-bundle-brief.md).
PLAN: none: lead-written steps below
STEPS:
1. Set "version" to "3.127.20" in plugins/fullstack-agents/.claude-plugin/plugin.json and in the fullstack-agents entry of .claude-plugin/marketplace.json (they read 3.127.19 now). Change nothing else in those files.
2. From the repository root: `rm -rf plugins/fullstack-agents-codex && python3 integrations/codex/scripts/build.py plugins/fullstack-agents-codex`. build.py takes the bundle version from the source plugin.json.
3. Do not hand-edit any generated bundle file. If the build fails, report the failing lines and stop.

ALLOWED_PATHS:
.claude-plugin/marketplace.json
plugins/fullstack-agents/.claude-plugin/plugin.json
plugins/fullstack-agents-codex/

AUTHORITATIVE: AGENTS.md; integrations/codex/scripts/build.py.
KNOWN-RED: none known.
ACCEPTANCE:
1. `python3 -m unittest discover -s tests/codex -p 'test_bundle_current.py'` passes.
2. `grep -rn '"version"' .claude-plugin/marketplace.json plugins/fullstack-agents/.claude-plugin/plugin.json plugins/fullstack-agents-codex/.codex-plugin/plugin.json` shows 3.127.20 for fullstack-agents in each.
3. `grep -n 'READY' plugins/fullstack-agents-codex/scripts/lib/cto_route.py` prints the READY constant if the bundle ships cto_route.py.
BUILD: python3 -m unittest discover -s tests/codex -p 'test_bundle_current.py'
FORBIDDEN: any path outside ALLOWED_PATHS, editing source files under plugins/fullstack-agents/ other than plugin.json, git commands that change state.
