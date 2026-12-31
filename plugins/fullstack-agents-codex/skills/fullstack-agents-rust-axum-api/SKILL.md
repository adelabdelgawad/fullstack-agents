---
name: fullstack-agents-rust-axum-api
description: "Rust Axum handlers, routers, extractors, middleware, error mapping, JWT auth, WebSocket and graceful shutdown."
---

## Codex runtime binding

Follow the bundle's `AGENTS.md` and `fullstack-agents-task-flow`: Codex leads,
Claude audits bounded diffs through `scripts/handoff.py`. Read only relevant
skill sections once. Existing user authorization wins over historical approval
steps. Native Codex roles replace Claude tools/dispatchers/hooks below. Bundle
paths resolve from the bundle; skill paths resolve beside `SKILL.md`. Validate
explicitly; do not assume historical hooks are running.

# Axum HTTP layer

Handlers extract, call one use case and map the result. Business rules live in the application layer.

- **Paths:** `/users/{id}` and `/files/{*path}` since Axum 0.8. `/users/:id` compiles and panics when the router is built.
- **Extractors:** the one that consumes the body (`Json`, `Form`, `Bytes`, `String`) comes last. `State` carries
  application state; `Extension` only per-request data set by middleware, such as claims. `TypedHeader` is in `axum-extra`.
- **Errors:** one type at the HTTP boundary implements `IntoResponse` and maps not found 404, validation 422, conflict 409,
  unauthenticated 401, forbidden 403, internal 500. Log internal detail; never put it, or a `sqlx::Error`, in a response.
- **Middleware:** `route_layer` covers only the routes registered before it, so authentication goes there; `layer` wraps
  everything, including the fallback, so tracing and timeouts go there. In `ServiceBuilder` the first one is outermost.
- **Tokens:** claims carry identity only. Authorization is resolved on the server for each request.
- **WebSocket:** ping on an interval, drop a peer that misses its pongs, and handle `Message::Close`. Proxies close idle
  connections silently.
- **Shutdown:** `axum::serve(...).with_graceful_shutdown(...)`.

An endpoint that Next.js reads also follows `rust-nextjs-contract`.
