TASK: docs/tasks/r257-defaults.md#T1
GOAL: Finish the Codex-first default for delegated triage scans. Three sentences still say the bounded-extractor is the default scan and Codex investigate is Grok-only; they contradict the new rung 1/2 in agents/lead/fullstack-agent.md (Codex `codex-task.sh investigate` first, bounded-extractor when Codex is unavailable). `codex:investigate` is ungated (scripts/codex-task.sh:141).
PLAN: none: lead-written steps below
STEPS:
1. plugins/fullstack-agents/skills/task-flow/references/skill-guide.md:310-313 (rung 3 "Delegated scan"): delegated scans go to Codex (`codex-task.sh investigate`, read-only) by default; `fullstack-agents:bounded-extractor` (Haiku) when Codex is unavailable; Grok investigate stays opt-in (`FSA_IMPLEMENTER=grok FSA_GROK_INVESTIGATE=1`). Keep rungs 1 and 2.
2. Same file line 424, the "Wide read-only scan" binding row: default `codex-task.sh investigate` (Codex); bounded-extractor when Codex is unavailable; Grok only with `FSA_IMPLEMENTER=grok FSA_GROK_INVESTIGATE=1`; keep "needs a `FILES:` block and a `REPORT:` line".
3. plugins/fullstack-agents/skills/task-flow/SKILL.md, "Briefs and scans" section, sentence "Bounded-extractor is default; Grok investigation is opt-in.": Codex investigate is the default delegated scan; bounded-extractor when Codex is unavailable; Grok investigation is opt-in. Same line count.
Change nothing else.

ALLOWED_PATHS:
plugins/fullstack-agents/skills/task-flow/references/skill-guide.md
plugins/fullstack-agents/skills/task-flow/SKILL.md

AUTHORITATIVE: AGENTS.md; prose: short plain sentences.
KNOWN-RED: none known.
ACCEPTANCE:
1. `grep -n 'Bounded-extractor is default' plugins/fullstack-agents/skills/task-flow/SKILL.md` prints nothing.
2. `grep -n 'bounded-extractor.*by default\|default `fullstack-agents:bounded-extractor`' plugins/fullstack-agents/skills/task-flow/references/skill-guide.md` prints nothing.
BUILD: true
FORBIDDEN: any other path or section, version bumps, git commands that change state.
