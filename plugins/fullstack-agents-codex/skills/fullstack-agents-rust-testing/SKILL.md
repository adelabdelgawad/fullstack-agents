---
name: fullstack-agents-rust-testing
description: "Rust tests — unit tests, use-case fakes, sqlx::test repository tests, HTTP tests with tower oneshot; writing or fixing Rust tests."
---

## Codex runtime binding

Follow the bundle's `AGENTS.md` and `fullstack-agents-task-flow`: Codex leads,
Claude audits bounded diffs through `scripts/handoff.py`. Read only relevant
skill sections once. Existing user authorization wins over historical approval
steps. Native Codex roles replace Claude tools/dispatchers/hooks below. Bundle
paths resolve from the bundle; skill paths resolve beside `SKILL.md`. Validate
explicitly; do not assume historical hooks are running.

# Rust tests

Test at the cheapest level that proves the behaviour, through the project's own runner:

| Behaviour | Level |
|---|---|
| Domain rule, value object | `#[test]` beside the code |
| Use-case orchestration | `#[tokio::test]` with small in-memory fakes of the ports |
| SQL, constraints, SQLSTATE mapping | `#[sqlx::test]` on the project's isolated database |
| Routing, auth, status codes, wire shape | `tower::ServiceExt::oneshot` on the built router |

- Never run a database test against the application's `DATABASE_URL`.
- HTTP tests check that an internal error never exposes its detail.
- No sleeps, real clocks or network in unit tests: inject the time.
- Name the behaviour (`create_rejects_empty_title`), one per test. `expect("why")`, not a bare `unwrap()`.
- A coverage percentage is a gate only when the project sets one.
