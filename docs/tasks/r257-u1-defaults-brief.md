TASK: docs/tasks/r257-defaults.md#T1
GOAL: Make two standing rules plugin defaults, not session instructions: (a) the lead sends test and benchmark runs to the `fullstack-agents:test-runner` subagent on Haiku, one batched call per verification, and reads the saved logs itself; (b) Codex-first labour: implementation, repairs, triage scans and first drafts go to Codex, and Opus keeps briefs, log and diff reading, review and the conclusion.
PLAN: none: lead-written steps below
STEPS:
1. plugins/fullstack-agents/agents/lead/test-runner.md: frontmatter `model: sonnet` -> `model: haiku`. Nothing else in it changes.
2. plugins/fullstack-agents/scripts/lib/agent_config.py:34 SUBAGENTS "test-runner": "sonnet" -> "haiku"; :35 BUILTIN "implementer": "claude" -> "codex". Leave the model slugs alone.
3. plugins/fullstack-agents/scripts/codex-task.sh:4, :118 comments and :122 `engine=${engine:-${FSA_IMPLEMENTER:-claude}}` -> default `codex` (FSA_IMPLEMENTER=claude still selects Claude). In the claude:investigate|claude:plan error text, say triage scans go to Codex investigate (FSA_IMPLEMENTER=codex).
4. plugins/fullstack-agents/agents/lead/fullstack-agent.md:36-40 ("You run test commands yourself through Bash ..."): replace with: test and benchmark runs (DB suites through the project's test script included) go to one `fullstack-agents:test-runner` Agent call per verification with `model: "haiku"`, exact `COMMANDS:` and a `LOGS:` dir; the lead reads the summary and failure lines from the saved logs itself; a single quick compile or lint check may stay inline in Bash. In the Routing table: rung 1/2 delegated triage scans (git log/blame/bisect, grep sweeps, fact tables) go to Codex (`codex-task.sh investigate`) first, bounded-extractor when Codex is unavailable; rung 3 source changes, repairs and first drafts go to the Codex implementer by default. Keep rung 0 (one grep yourself) and the "never delegated" row.
5. plugins/fullstack-agents/skills/task-flow/SKILL.md lines 7-12 (default implementer is Codex; Claude Sonnet is the alternative via FSA_IMPLEMENTER=claude or the implementer switch; tests go to the Haiku test-runner as in step 4) and line 22 (light path: a single focused check may run inline, tee'd to a log). Keep the file within +5 lines.
6. plugins/fullstack-agents/skills/task-flow/references/skill-guide.md: the Roles table (lines 12-27) and any sentence saying the lead runs tests itself or that the default implementer is Claude/Sonnet: align with steps 4-5. Do not rewrite other sections.
7. docs/FULLSTACK_AGENTS_WORKFLOW_DESIGN.md:734 "The lead runs the fast suites itself; slow ones go to `test-runner`." -> "Test and benchmark runs go to `test-runner` on Haiku, one batched call per verification; the lead reads the saved logs. A single quick compile check may stay inline." Change only that line.
8. Update only the assertions on the built-in implementer / test-runner model in tests/dashboard/test_agent_config_api.py and tests/codex/test_agent_settings.py.
ALLOWED_PATHS:
plugins/fullstack-agents/agents/lead/test-runner.md
plugins/fullstack-agents/agents/lead/fullstack-agent.md
plugins/fullstack-agents/skills/task-flow/SKILL.md
plugins/fullstack-agents/skills/task-flow/references/skill-guide.md
plugins/fullstack-agents/scripts/lib/agent_config.py
plugins/fullstack-agents/scripts/codex-task.sh
docs/FULLSTACK_AGENTS_WORKFLOW_DESIGN.md
tests/dashboard/test_agent_config_api.py
tests/codex/test_agent_settings.py

AUTHORITATIVE: AGENTS.md (repo root); prose style: short plain sentences.
KNOWN-RED: none known.
ACCEPTANCE:
1. `grep -n '^model: haiku' plugins/fullstack-agents/agents/lead/test-runner.md` prints one line.
2. `python3 -c 'import sys;sys.path.insert(0,"plugins/fullstack-agents/scripts/lib");import agent_config as a;assert a.SUBAGENTS["test-runner"]=="haiku" and a.BUILTIN["implementer"]=="codex"'` exits 0.
3. `grep -n 'yourself through Bash' plugins/fullstack-agents/agents/lead/fullstack-agent.md plugins/fullstack-agents/skills/task-flow/SKILL.md` prints nothing.
BUILD: bash -n plugins/fullstack-agents/scripts/codex-task.sh && python3 -m py_compile plugins/fullstack-agents/scripts/lib/agent_config.py
FORBIDDEN: editing plugins/fullstack-agents-codex/ (rebuilt later), version bumps, git commands that change state, any path not listed.
