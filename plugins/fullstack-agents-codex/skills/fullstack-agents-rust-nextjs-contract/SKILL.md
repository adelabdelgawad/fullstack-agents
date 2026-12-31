---
name: fullstack-agents-rust-nextjs-contract
description: "Wire contract for Rust endpoints consumed by Next.js — camelCase JSON, pagination, filters, list envelopes, auth, route prefixes and OpenAPI."
---

## Codex runtime binding

Follow the bundle's `AGENTS.md` and `fullstack-agents-task-flow`: Codex leads,
Claude audits bounded diffs through `scripts/handoff.py`. Read only relevant
skill sections once. Existing user authorization wins over historical approval
steps. Native Codex roles replace Claude tools/dispatchers/hooks below. Bundle
paths resolve from the bundle; skill paths resolve beside `SKILL.md`. Validate
explicitly; do not assume historical hooks are running.

# Rust to Next.js wire contract

The frontend must not notice which backend serves an endpoint. The source of truth is the contract the project names,
usually its OpenAPI file with the generated client. Where it names none, read one real response of the closest existing
endpoint, or the frontend's types, and match it field for field.

- **JSON bodies** are camelCase: `#[serde(rename_all = "camelCase")]` on every wire type. **Query parameters** are
  snake_case (`is_active`).
- **Fields:** bilingual pairs `nameEn`/`nameAr`, soft delete `isActive`, audit `createdAt`/`updatedAt`, ISO 8601 times
  with a timezone, ids as their plain value.
- **Lists** take `limit` and `skip` and return the items with `total`, in the envelope the existing endpoints use. Costly
  facet counts and unbounded option lists get their own endpoint with the same filters
  (`skills/fullstack-agents-data-table/references/list-loading.md`).
- **Filters:** `search` matches the entity's display fields without case; an absent `is_active` means all.
- **Authentication:** accept the same bearer tokens as the other services and apply the same CSRF rule. 401 means not
  signed in and starts the frontend's token refresh; 403 means not allowed.
- **Paths** match what the proxy forwards after stripping `/backend`, with the same path shape and status codes as
  neighbouring endpoints: 201 for create, 404, 409, 422.
- After a contract change, update the contract file and regenerate the client; never hand-write the generated types.
