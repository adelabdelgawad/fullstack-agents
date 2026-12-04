GOAL: Office agent window: the Issues tab lists the session's Issues (each = the prompt the user sent + the lead's understanding, with status), a new Tasks tab after Runs holds the tracked task list moved out of Information, and the Terminal, Team and Scores tabs are removed for every agent including the CTO.
TASK: docs/tasks/issues.md#I2
PLAN: none: lead plan below
DOCUMENT: docs/REACT_DASHBOARD.md (Office row); a parallel unit adds `request_inbox.issues(cwd) -> list[dict]` with fields id, text, understanding, status (open|in_progress|done|dropped), owner, received_session, at, done_at. It may not exist yet when you run: call it through getattr and treat a missing function or any exception as no issues.
SITES/STEPS:
1. fsa-dashboard card builder (~:2887-2939): fold the project's issues once per state build per repo (main_root as cwd). card["issues"] = {"open": [...], "in_progress": [...], "done": [last 10 done/dropped by done_at], "unowned": [...]}: owned = owner in the card's session ids; unowned = open/in_progress issues of the repo whose owner is no live session of any card (same list on each lead card of that repo). Each item: id, text (capped 4000 chars), understanding, status, at, done_at.
2. Issues becomes one of OUR tabs (like Information/Chat): AgentTab adds "Issues"; AgentMonitor renders it through render() and drops upstream's IssuesTab/IssueLine for it; OfficeView.agentTab renders it from the card (state.cards by agent.cardKey) via a new component dashboard/src/views/office/IssuesPanel.tsx. adapter.ts keeps the current-card `issue` for Status unchanged. Workers do not get an Issues tab (Issues belong to the lead session).
3. IssuesPanel.tsx: sections In progress / Open / Unowned in this project / Recently done; each issue shows id, a status chip, the prompt text (clamped to 3 lines, click to expand, whitespace preserved) and "Understood as: <understanding or (no understanding recorded)>"; no route link; expand via a <button aria-expanded>. AgentMonitor.tsx (our fork): remove Terminal, Team and Scores from TABS, their icons and their tab components (TerminalTab, TeamTab, ScoresTab) and any now-dead helpers; add "Tasks" (icon ☑) right after Runs.
4. AgentTabs.tsx: AgentView drops Terminal/Team/Scores, AgentTab adds "Tasks". OfficeView.tsx tabsFor: CTO ["Information", "Chat", "Herdr"]; leads ["Information", "Console", "Chat", "Status", "Issues", "Runs", "Tasks"], workers the same without Issues; agentTab renders Tasks → the card's tracked task list (the same rendering InfoTab uses for `.tracked-tasks`, reused, not copied) and Information no longer shows it in the office window (an InfoTab prop; the side panel elsewhere keeps its tasks).
5. Rebuild plugins/fullstack-agents/scripts/lib/dashboard-react/app.js and app.css with npm run build.
6. Tests: monitor.test.tsx: dock shows exactly the tabsFor list (no Terminal/Team/Scores, Tasks after Runs); Issues tab renders text + understanding + sections. issues.test.tsx: IssuesPanel sections, fallback text, expand button. tests/dashboard/test_office_issues.py: card["issues"] grouping with a fake request_inbox.issues (owned, unowned, done cap, missing function).
ALLOWED_PATHS:
plugins/fullstack-agents/scripts/fsa-dashboard
dashboard/src/views/office/IssuesPanel.tsx
dashboard/src/views/office/issues.test.tsx
dashboard/src/views/paperclip/AgentMonitor.tsx
dashboard/src/views/paperclip/AgentTabs.tsx
dashboard/src/views/paperclip/monitor.test.tsx
dashboard/src/views/OfficeView.tsx
dashboard/src/panel/InfoTab.tsx
dashboard/src/lib/types.ts
dashboard/src/styles/office.css
tests/dashboard/test_office_issues.py
plugins/fullstack-agents/scripts/lib/dashboard-react/app.js
plugins/fullstack-agents/scripts/lib/dashboard-react/app.css

BASELINE: vitest 252 OK, tsc -b and build green; tests/dashboard 743 OK at 765addf.
PATTERN: monitor.test.tsx (AgentTabsProvider, createRoot + act); tests/dashboard/test_office_teams.py for fsa-dashboard state tests.
ACCEPTANCE:
1. Type, test, build green — check: cd dashboard && npx tsc -b && npx vitest run && npm run build expect: built in
2. Server grouping — check: python3 -m unittest tests.dashboard.test_office_issues tests.dashboard.test_office_teams expect: OK
3. Headless: agent window tabs exactly as step 4; Issues shows prompt + understanding; Tasks shows the tracked list; Information no longer does — inspection: lead
KIND: code
SCOPE_WHY: Office agent window tabs and Issues data
DEPENDS: plugins/fullstack-agents/scripts/lib/request_inbox.py (read only)
BUILD: cd dashboard && npx tsc -b && npx vitest run && npm run build && cd .. && python3 -m unittest tests.dashboard.test_office_issues tests.dashboard.test_office_teams
SKILLS: senior-engineer
FORBIDDEN: editing dashboard/vendor/**; editing request_inbox.py or any scripts/lib/*.py; npm install or new deps; git commands that write.
