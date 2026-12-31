---
name: fullstack-agents-backend-migration-from-frontend
description: "Port a backend to a new framework with behavioral equivalence, reverse-engineered from every frontend request (validation, permissions, transactions, responses, side effects). Not for greenfield backends."
---

## Codex runtime binding

Follow the bundle's `AGENTS.md` and `fullstack-agents-task-flow`: Codex leads,
Claude audits bounded diffs through `scripts/handoff.py`. Read only relevant
skill sections once. Existing user authorization wins over historical approval
steps. Native Codex roles replace Claude tools/dispatchers/hooks below. Bundle
paths resolve from the bundle; skill paths resolve beside `SKILL.md`. Validate
explicitly; do not assume historical hooks are running.

# Backend Migration Driven by Frontend Analysis

## Objective

**The frontend is the source of truth.** Every backend implementation must be
derived by understanding how the frontend actually behaves.

Do NOT rewrite the backend endpoint-by-endpoint. Instead, reverse-engineer the
entire application behavior starting from the UI. Implementation begins only
after the original backend behavior is fully understood.

**Behavioral equivalence is more important than framework equivalence.**

## How This Fits the Plugin

- **Pick the target lane first.** The *new* backend is written using the
  plugin's lane skills: Python → `fastapi` or `python-clean-architecture`;
  Rust → `rust-clean-architecture` + `rust-axum-api` + `rust-sqlx`. This skill
  governs *what behavior to reproduce*; the lane skills govern *how to write it*.
- **Preserve the wire contract.** Any endpoint the Next.js frontend consumes must
  keep camelCase JSON, `limit`/`skip` pagination, and `total` list envelopes —
  see `rust-nextjs-contract`. The frontend adapts to nothing.
- Never drop original behavior in the name of a cleaner design.

## Investigation Phase

For every frontend page, identify every: API request · websocket connection ·
upload · download · polling request · realtime subscription · authentication
request.

For every request, locate the backend endpoint — and do NOT stop there.

## Recursive Backend Discovery

Starting from the endpoint, recursively trace execution until every executed
path is understood:

```
Frontend → HTTP Request → Router → Controller → Middleware → Authentication →
Authorization → Validation → Service → Domain Services → Repositories →
Database → External Services → Background Jobs → Events → Notifications →
Logging → Caching → Response
```

**Never stop after locating the controller.** Continue tracing until every path
is understood.

## Build a Complete Mental Model

Before implementing anything, identify: business rules · validation rules ·
permission rules · role restrictions · ownership checks · transactions ·
concurrency handling · database constraints · error handling · retry logic ·
caching · Redis usage · events · message queues · notifications · audit logs ·
file storage · external integrations · feature flags · configuration · scheduled
jobs · side effects — everything executed directly or indirectly.

Open every helper a function calls, and every shared type, constant and configuration value that affects the request.
Do not infer behavior from a name.

## Migration Rules

Only after understanding the original implementation should the new backend be
written. It must preserve: business behavior · validation · permissions ·
transactions · error responses · logging · caching · events · performance
characteristics · response formats · status codes · pagination · filtering ·
sorting · search behavior · side effects.

**Framework translation only.** Translate framework-specific concepts; do NOT
redesign architecture unless explicitly requested. Preserve business logic
exactly.

## Validation Before Completion

For every frontend request, verify all of:

✓ Request payload matches · validation matches
✓ Authentication matches · authorization matches
✓ Database behavior matches · response payload matches
✓ Status codes match · side effects match · error responses match
✓ Logging matches · notifications matches · events match
✓ Background processing matches

## Completion Criteria

The migration is NOT complete because the API compiles. It is complete only when
**every frontend interaction produces behavior equivalent to the original
application.**

Never declare success until every frontend feature has been verified against the
original implementation.
