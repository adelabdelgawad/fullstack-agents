# R464 phase report

## HEAD 2cc4090
Logs live in /tmp/r464-port. From dashboard, npm run typecheck (base.types), npm test (base.tests, 312 passed), npm run build -- --outDir /tmp/r464-port/base (base.build) passed. From root, uv run --no-project --with pytest pytest tests/dashboard -q (base.pytest) had 900 passes and five existing failures in Codex agent detection, task format, session resolution and task tracking.
Playwright replay via bash /tmp/r464-port/bench base (base.gate), fresh Chromium contexts, five runs, eight recorded cards and a two-turn transcript. Median gzip app.js plus app.css 836703 bytes, navigation to Agents queue row 217.9 ms, state response to changed title 8.1 ms, history response to turn card 10.9 ms. Timings end at the animation frame with layout. Limits 920373 bytes, 239.69 ms, 8.91 ms and 11.99 ms.

## A1 9208e28e1fde68185c394fd210f1d4df523670eb
npm run typecheck, npm test (313 passed), npx vite build --outDir /tmp/r464-port/a1, bash /tmp/r464-port/smoke a1 passed (a1.types, a1.tests, a1.build, a1.smoke). Router fallback repaired, audit PASS (a1.audit). No Python changes. Five-run frame medians (a1.frame) 864917 bytes, 181.7 / 5.6 / 15.9 ms. Thread misses 11.99 ms. To separate frame scheduling from render work, bench also records synchronous layout on mutations (base.gate vs a1.gate), 177.4 / 6.2 / 3.0 ms vs 181 / 5.7 / 3.1 ms. No change to the original frame limits.

## A2 e64a63c112717b6d274529442e4215bb990a1a25
Same commands as A1 with a2 prefix. Typecheck, 313 Vitest tests, build, route smoke, audit passed. Five-run medians (a2.frame) 891831 bytes, 194.1 / 12.4 / 12.2 ms. List and thread over relative limits, list under 100 ms. Layout probe a2.gate 199.3 / 10 / 3.2 ms. Bundle stop condition clear. No server changes.

## A3 e90bbb86b96906fe35c6e92694fb6c181b425f89
Same commands with a3 prefix, 313 passed. Python license probe a3.licenses verifies 21 assets. CSS utilities built separately with node /tmp/r464-port/css.mjs (css.log). Audit requested dependency evidence and scoped token generation, then passed (a3.audit). JS and CSS identical to A2 before Sessions imports them. Five-run frame medians 891831 bytes, 299.6 / 10.9 / 11.8 ms (load and list exceed limits). Layout probe 289.5 / 10.6 / 4.5 ms. Identical builds varied on this shared host.

## B 1b2ec580867495225e00eac1cb2714cde8864ea0

The dashboard build and typecheck used dashboard/ as working directory. The preview ran at 127.0.0.1:8799 with the checkout server and at 127.0.0.1:5177 with Vite serving the scratch output. The scratch proxy sent only /api and /static to the backend so /next loaded the new build. No release or built assets were staged. The live dashboard and existing .fsa-logs-* directories were left alone.

| Chromium median, five runs | gzip bytes | first row ms | list update ms | thread ms |
| --- | ---: | ---: | ---: | ---: |
| Starting HEAD 2cc4090 | 836703 | 217.9 | 8.1 | 10.9 |
| Paired HEAD 2cc4090 | 836703 | 223.1 | 8.3 | 13.9 |
| Final Agents and History | 896945 | 198.3 | 6.1 | 11.7 |
| Final Sessions | 896945 | 217.2 | 7.9 | 3.8 |

R469 passed for both final routes against both baselines. The bundle grew 7.2%. The worker host had variable load and frame scheduling, so small millisecond differences should be interpreted cautiously. The paired run alternated the order of builds and used fresh contexts with routing enabled, which disables HTTP caching. The fixture replays one recorded state, the same state with changed card titles, and one session history. Thread timing covers the first history turn on this fixture. The extra conversation and Git endpoints return empty fixtures for that measurement. Live preview checks covered the full UI separately. The supplemental immediate-layout measurement (b.layout) showed Agents update 8.3 ms against 6.7 ms in that separate HEAD run. This diagnostic excludes the wait for a frame. It is outside 10% and below 100 ms.

Evidence under /tmp/r464-port

- npm run typecheck && npm test (b.final.check), 316 passed. npx vite build --outDir /tmp/r464-port/b (b.build).
- uv run --no-project --with pytest pytest tests/dashboard -q (b.pytest). 900 passed, same five failures by exact test name as base.pytest. No changes to unrelated task-tracking or process detection code.
- bash /tmp/r464-port/smoke b (b.smoke), all prior routes and browser back/forward. bash /tmp/r464-port/screens (b.screens), live Sessions selection, mobile back and filter, zero non-GET requests. Desktop 1440x900.png, mobile 390x844.png and 390x844-thread.png. Screenshots and recordings remain local.
- bash /tmp/r464-port/pair b (b.pair) and bash /tmp/r464-port/layoutbench b (b.layout). Starting baseline frame data in base.frame, supplemental baseline in base.gate.
- b.forbidden empty. a3.licenses verified all 21 assets. B uses the existing conversation GET for replies and tool steps because session-history supplies prompts and usage. Only open user blockers receive the Waiting on you badge. Other waiting sessions show Waiting.
- B audit passed after the waiting badge correction (b.audit). Both preview processes stopped.

## Adel’s preview on 18 December 2026

Open [Sessions on adel](http://adel:8799/next/sessions) or [Sessions on the LAN](http://10.23.60.1:8799/next/sessions). No Tailscale interface was visible on this host. Use the same hostname and browser as the live dashboard to reuse its UCM login. If access returns 403, run `cat ~/.local/state/fullstack-agents/r464-preview-465ff32/open-url` as Adel on the server and open the private link. It contains the dashboard token. Keep it private.

The transient user service `r464-preview.service` started with PID **95300** and listens on `0.0.0.0:8799`. Stop just this preview on the server with `systemctl --user stop r464-preview.service`. Check it with `systemctl --user status r464-preview.service`.

The isolated build of main at `465ff32` uses `--repo /home/adel/workspace/ucm --runs /home/adel/.codex/kc-runs`. The LAN address served the Sessions page from the host. The local state API returned the UCM path and six sessions. Chromium displayed six rows and opened session history. Remote DNS and reachability from Adel’s machine were not tested. Port 8766 and installed releases were untouched.
