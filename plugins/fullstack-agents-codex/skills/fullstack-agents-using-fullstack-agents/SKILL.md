---
name: fullstack-agents-using-fullstack-agents
description: "Which fullstack-agents skill fits the work, when the choice is unclear."
---

## Codex runtime binding

Follow the bundle's `AGENTS.md` and `fullstack-agents-task-flow`: Codex leads,
Claude audits bounded diffs through `scripts/handoff.py`. Read only relevant
skill sections once. Existing user authorization wins over historical approval
steps. Native Codex roles replace Claude tools/dispatchers/hooks below. Bundle
paths resolve from the bundle; skill paths resolve beside `SKILL.md`. Validate
explicitly; do not assume historical hooks are running.

# Choosing a skill

Load the skill that matches the files you change, once per session, and skip it when it does not apply. Project
instructions win over every skill. Take the language from the file or service and never mix Python and Rust idioms.

| Work | Skill |
|---|---|
| List page or table / other Next.js page / fetch layer | data-table / nextjs / fetch-architecture |
| Rust change / HTTP / SQL / tests / checks | rust-correctness / rust-axum-api / rust-sqlx / rust-testing / rust-quality-gates |
| Rust endpoint read by Next.js | rust-nextjs-contract |
| Where Rust code belongs / new Python domain service | rust-clean-architecture / python-clean-architecture |
| Existing FastAPI / worker / scheduled job / WebSocket server | fastapi / celery / tasks-management / websocket |
| Containers and proxy | docker |
| Bug, slowness / many errors at once | debug / batch-error-resolution |
| Browser call audio | webrtc-media |
| Web extraction, browser tests, UI acceptance | browser-automation |
| Port a frontend / a backend | frontend-transformation / backend-migration-from-frontend |
| Unfamiliar service / refactor or shared module | codebase-scanning / senior-engineer |
| Project principles / costly trade-off / vague request | constitution / fusion-panel / prompt-polish |
| Production rows / shared operations / two hosts | production-data-change / team-coordination / cross-host-coordination |
| Past sessions / disk cleanup | session-review / workspace-hygiene |
| How a change is planned, checked and reviewed | task-flow |

New service without a stated language: ask. Rust suits long-running, high-throughput services; Python suits data work and
extending an existing FastAPI service.
