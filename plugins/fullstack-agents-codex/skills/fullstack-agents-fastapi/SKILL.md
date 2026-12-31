---
name: fullstack-agents-fastapi
description: "Python FastAPI CRUD modules — SQLAlchemy models, Pydantic schemas, routers and REST endpoints in the simplified pattern."
---

## Codex runtime binding

Follow the bundle's `AGENTS.md` and `fullstack-agents-task-flow`: Codex leads,
Claude audits bounded diffs through `scripts/handoff.py`. Read only relevant
skill sections once. Existing user authorization wins over historical approval
steps. Native Codex roles replace Claude tools/dispatchers/hooks below. Bundle
paths resolve from the bundle; skill paths resolve beside `SKILL.md`. Validate
explicitly; do not assume historical hooks are running.

# FastAPI modules (simplified pattern)

For services that already use this pattern. A new domain-driven service uses `python-clean-architecture`. The project's
own files win over the names below.

- **Session:** one per request, through the typed `session: SessionDep`, passed down. Not `Depends(get_session)`.
- **Router** (`api/routers/setting/{entity}_router.py`): validates and delegates to a service. Direct queries only for a
  simple entity without business rules. Register it in `core/app_setup/routers_group/setting_routers.py`.
- **Service** (`api/services/`): business rules, orchestration, external systems.
- **CRUD helper** (`api/crud/{entity}.py`): plain async functions, session first, `flush()` and never `commit()`; the
  caller commits. Create one only for a query used three or more times.
- **Schemas** (`api/schemas/`, `api/http_schema/`): inherit `CamelModel`, so JSON is camelCase.
- **Errors:** `DetailedHTTPException` with a `status` constant.
- **Order for a new entity:** model, schemas, CRUD helper if reused, router, registration.

On demand, one file per topic in `references/`: `model-pattern.md`, `schema-pattern.md`, `crud-helper-pattern.md`,
`service-pattern.md`, `router-pattern.md`, `file-upload-pattern.md`, `testing-pattern.md`, `response-types-pattern.md`,
`middleware-pattern.md`, `form-data-pattern.md`.
