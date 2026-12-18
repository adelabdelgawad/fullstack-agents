# R464 plan rev 2: dashboard on T3 Code's stack + Sessions view (read-only)

Requests: cto:R464, R468 ("turn our app into their tech"), R469 ("no degraded performance"). Ledger: `docs/tasks/r464-sessions-web.md`.
Implementer: Codex. Deploy class: none — DEPLOY HOLD, no release, no bundle commit (`scripts/lib/dashboard-react/*` is release-only), 8766 untouched, read-only (no POST from new code).
T3 reference: MIT, T3 Tools Inc., commit 821f41ed, `apps/web`.

## Fact base (read in source)
- Our state is not zustand: `dashboard/src/store.ts` is a 376-line `useSyncExternalStore` store; 41 files call `useStore`/`store.get/set`. zustand is used only by the vendored `vendor/paperclip-office` adapter (vendored fork: left as is).
- Routing is `store.ts` `View` + `setView`/`viewFromPath` + `history.pushState`, popstate in `components/Layout.tsx:106-109`.
- Server index routes (`fsa-dashboard` do_GET): `/`, `/next`, `/next/agents`, `/next/cto`, `/next/herdr`, `/next/history`, `/next/office`, `/next/goals`. Client views: agents (default, also goals), cto, herdr, history, office.
- T3 containers (Sidebar 4.4k lines, ChatView, MessagesTimeline) import `@t3tools/*`: reimplemented, not copied.

## Phase A — app shell on T3's tech
A1 Router: add `@tanstack/react-router` + `@tanstack/router-plugin` (vite, `autoCodeSplitting` off: one-file bundle stays), file routes `src/routes/{__root,index,agents,cto,herdr,history,office,goals,sessions}.tsx`, `basepath: "/next"`. Remove `View`/`setView`/`viewFromPath`/pushState/popstate; nav uses `<Link>`; `index` keeps today's `/`→last view redirect.
A2 State: add `effect` + `@effect/atom-react`. `state`, `herdrData`, `node(s)`, `nodeStates`, `fleet`, `toasts`, `openKey/openRun/tab2`, `wall`, `favOnly`, `ctx`, `offline` become atoms in `src/state/atoms.ts`; components read with `useAtomValue`. Action functions (`openCard`, `toast`, `setFleet`, `load`…) keep their names and signatures so call sites change only their reads. Polling (`load` every 4s) unchanged.
A3 Portable copies (lead `cp`s verbatim, MIT header added, implementer adapts `~/` imports only). Into `dashboard/src/components/t3/`, from `apps/web/src/components/ui/`: `button.tsx`, `badge.tsx`, `scroll-area.tsx`, `collapsible.tsx`, `collapsible-section-header.tsx`, `separator.tsx`, `skeleton.tsx`, `kbd.tsx`, `input.tsx`, `toggle.tsx`, `toggle-group.tsx`, `empty.tsx`, `tooltip.tsx`, `portal-container.ts`, `open-popups.tsx`, `closing-positioner.tsx`; from `components/chat/`: `WorkLog.tsx`, `ThreadDetailsSection.tsx`, `FileToolResult.tsx`. `lib/utils.ts` imports `@t3tools/*`, so only its `cn` is copied (to `t3/utils.ts`); `tooltip.tsx` drops its `windowControlsOverlay` import (Electron only). Design tokens from `index.css` into `styles/t3.css`. `THIRD_PARTY_NOTICES.md` (repo root) lists every file with its T3 path. Final list confirmed against each file's imports at copy time; any file pulling `@t3tools`, `effect` internals of T3, `gt-react` or Clerk is dropped, not patched.
Out: Clerk, gt-react i18n, T3 Connect, T3 server/contracts, Electron code.

## Phase B — Sessions view (`/next/sessions`, on the new router and atoms)
B1 `views/sessions/`: project-grouped sidebar (by `card.repo`, else `card.key`), status pill from one `sessionStatus.ts` over existing `needsHuman`/`isRunning`/`isStale` (`lib/cards.ts:52,107,109`), filters All / Waiting on you / Working / Stale / Done + search; narrow (<900px) single column with back button.
B2 Thread from `/api/session-history` (selected session only), Markdown via existing `react-markdown`, tool steps via copied `WorkLog`. Details panel: open ledger rows, open blockers (`task_tracking.blockers`, `kind:user` first), latest-commit diff via `/api/changes`→`/api/files?ref`→`/api/diff`. "Waiting on you" lists every open `kind:user` blocker across sessions.
Data: existing endpoints only; no new state files or endpoints. Server edit: add `/next/sessions` to the index-route tuple (one line).

## Units and order
A1 → A2 (both touch `store.ts`, `App.tsx`, `Layout.tsx`); A3 copy runs beside A1 (disjoint: `components/t3/`, `styles/t3.css`, notices). B1 ∥ B2 after A2 (disjoint folders/files). Brief per unit with `ALLOWED_PATHS`; A2 raises `FSA_MAX_ALLOWED_PATHS` to the 41 importing files.

## Acceptance
1. Every old route renders on the new router: `/next`, `/next/agents`, `/next/cto`, `/next/herdr`, `/next/history`, `/next/office`, `/next/goals`, plus `/next/sessions` — Playwright smoke visits each against the preview server and asserts the view's root element; back/forward works; `components/layout.test.tsx` updated and green.
2. `npm run typecheck`, `npm test` (vitest, all existing suites), `pytest tests/dashboard` green against a baseline taken on HEAD 2cc4090 first.
3. New vitest: `sessionStatus` (4 statuses, waiting precedence), grouping, waiting filter = open `kind:user` only, details hides closed rows, no non-GET `fetch` from `views/sessions/`.
4. `rg '@t3tools|gt-react|@clerk' dashboard/src` empty; every file in `components/t3/` carries the MIT notice and appears in `THIRD_PARTY_NOTICES.md`.
5. R469 performance gate, same data before (HEAD 2cc4090) and after: one recorded `/api/state` + `/api/session-history` snapshot replayed through Playwright `route()`, Chromium, cache disabled, median of 5 runs:
   - gzipped `app.js` + `app.css` (vite build to a scratch outDir) — target: ≤ +10% over baseline;
   - first load to interactive (navigation start → first agents card / session row painted) — target: ≤ baseline +10%;
   - update time (state response delivered → list re-rendered) for the Agents list (before/after) and Sessions list (after); thread render for History (before) vs Sessions thread (after) — target: ≤ baseline +10%, list update < 100 ms.
   Numbers go in the ledger and the final report; any miss is named with its cause (expected main risk: `effect` runtime in the bundle).

## Preview
Repo checkout `fsa-dashboard serve --host 127.0.0.1 --port 8799` (vite's proxy target) + `vite --host 127.0.0.1 --port 5177`; screenshots 1440×900 and 390×844 into `.fsa-logs-r464/`; both stopped after.

## Risks
- Bundle growth from `effect` + router (mitigation: per-module imports, measure after A2 before B starts; stop and report if > +10%).
- A2 touches 41 files; behaviour drift caught by the existing vitest suites plus the route smoke.
- `/api/session-history` parses whole transcripts: fetch only for the selected session.
