---
name: fullstack-agents-rust-sqlx
description: "Rust SQLx and PostgreSQL — query macros, repositories, transactions, FromRow, pools, migrations, offline cache and SQLSTATE mapping."
---

## Codex runtime binding

Follow the bundle's `AGENTS.md` and `fullstack-agents-task-flow`: Codex leads,
Claude audits bounded diffs through `scripts/handoff.py`. Read only relevant
skill sections once. Existing user authorization wins over historical approval
steps. Native Codex roles replace Claude tools/dispatchers/hooks below. Bundle
paths resolve from the bundle; skill paths resolve beside `SKILL.md`. Validate
explicitly; do not assume historical hooks are running.

# SQLx and PostgreSQL

Repositories live in infrastructure and receive `&mut PgConnection` from the use case, which owns the transaction.

- **Queries:** prefer the checked macros; runtime `query()` where the project already uses it or the SQL is dynamic. User
  input always goes in `$n` binds. Since SQLx 0.9 runtime `query()` takes a `&'static str` or an `AssertSqlSafe` wrapper.
- **Rows:** `fetch_optional` for a lookup that may miss; `fetch_one` only when absence is a bug. Row structs stay private to
  infrastructure and never reach the wire.
- **Executors:** a function generic over `Executor<'e, Database = Postgres>` accepts a pool, a connection or a
  transaction. An object-safe port takes `&mut PgConnection`.
- **Transactions:** commit explicitly; dropping one rolls it back. A repository never opens its own.
- **Lists:** a paged `ORDER BY` ends with a unique tie-breaker such as `, id`. Costly counts and unbounded option lists stay
  out of the list query (`skills/fullstack-agents-data-table/references/list-loading.md`).
- **Pool:** its size comes from configuration, with an acquire timeout.
- **Migrations:** keep the project's file naming. A destructive statement needs `-- @destructive` and a rollback plan.
- **Offline cache:** after a schema or query change run `cargo sqlx prepare` and commit `.sqlx/`.

Map errors at the repository; `sqlx::Error` never leaves infrastructure:

| SQLSTATE | Repository error | Application error |
|---|---|---|
| row not found | `NotFound` | `NotFound` |
| 23505 unique | `UniqueViolation` | `Conflict` |
| 23514 check | `CheckViolation` | `Validation` |
| 23503 foreign key | `ForeignKeyViolation` | `Conflict` |
| other | `Database` | `Internal`, logged and hidden |
