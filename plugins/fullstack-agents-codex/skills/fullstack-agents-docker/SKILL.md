---
name: fullstack-agents-docker
description: "Docker Compose, containers, nginx reverse proxy, SSL and service wiring for fullstack apps. Not for application code inside containers."
---

## Codex runtime binding

Follow the bundle's `AGENTS.md` and `fullstack-agents-task-flow`: Codex leads,
Claude audits bounded diffs through `scripts/handoff.py`. Read only relevant
skill sections once. Existing user authorization wins over historical approval
steps. Native Codex roles replace Claude tools/dispatchers/hooks below. Bundle
paths resolve from the bundle; skill paths resolve beside `SKILL.md`. Validate
explicitly; do not assume historical hooks or dashboards are running.

# Docker infrastructure

Match existing compose, networks, volumes and environment conventions. Reuse
shared infrastructure; keep secrets out of committed configuration. Read Key
Patterns and Environment Variable Strategy before edits, then only relevant
service/network/Dockerfile examples. Follow project deployment authorization;
generating infrastructure does not authorize deploying it.

The examples carry no image versions. Take each one from the project: its compose files and Dockerfiles, then
`.python-version`/`requires-python` or `.nvmrc`/`engines`. For a new service read the current stable or LTS tag from the
registry or vendor page, never from memory, and pin it in `.env` or as a build argument. A new database major needs a
data migration: read the image's page first. The examples set `PGDATA` because images since PostgreSQL 18 refuse the
older default path; never add or change it on a service that already holds data, or it starts with an empty database.

## Detailed guide

Complete rules/examples: [references/skill-guide.md](references/skill-guide.md).
Read shared requirements and relevant sections before acting. Use bounded reads
(200 lines by default, project limits win); do not load every example or reread
sections still in context. Prose/code paths resolve beside this `SKILL.md`;
Markdown links are relocated.

- Line 5: When to Use This Skill
- Line 13: Architecture Overview
- Line 55: Directory Structure
- Line 92: Core Services
- Line 202: Environment Variable Strategy
- Line 219: Network Architecture
- Line 233: Dockerfile Patterns
- Line 265: Key Patterns
- Line 274: References
