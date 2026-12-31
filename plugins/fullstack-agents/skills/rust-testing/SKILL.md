---
name: rust-testing
description: Rust tests — unit tests, use-case fakes, sqlx::test repository tests, HTTP tests with tower oneshot; writing or fixing Rust tests.
---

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
