---
name: fullstack-agents-rust-correctness
description: "Rust safeguards the compiler does not enforce — async blocking, locks across await, panics, connection scope, enum matching, unsafe. For Rust source changes."
---

## Codex runtime binding

Follow the bundle's `AGENTS.md` and `fullstack-agents-task-flow`: Codex leads,
Claude audits bounded diffs through `scripts/handoff.py`. Read only relevant
skill sections once. Existing user authorization wins over historical approval
steps. Native Codex roles replace Claude tools/dispatchers/hooks below. Bundle
paths resolve from the bundle; skill paths resolve beside `SKILL.md`. Validate
explicitly; do not assume historical hooks are running.

# Rust safeguards

Project rules win. These cover mistakes that compile and fail later:

- Never block a Tokio worker: file I/O, heavy CPU and blocking clients go to `tokio::task::spawn_blocking` or an async
  equivalent. A blocked worker stalls every task on it.
- Never hold a lock guard across an unrelated `.await`; take several locks in one documented order.
- Acquire a database connection late and release it before unrelated awaits.
- Return errors with `?`. No `unwrap`, `expect` or `panic!` outside tests, startup and an unreachable case whose message
  says why.
- Match every variant of the project's own enums; no catch-all `_` that would hide a new one.
- No `unsafe` in application services. FFI or a sound abstraction that needs it: one module, a safety contract on every
  block, tests for the invariants, and never `transmute` as a shortcut.
- Fix a borrow or lifetime error by changing ownership or scope, never by a `.clone()` that only silences it.
