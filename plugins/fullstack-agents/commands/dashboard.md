---
description: Start, stop or show the host-level agent dashboard (survives session close)
argument-hint: start | stop | status
allowed-tools: Bash
---

# Dashboard Command

Run the dashboard control script for the current repository and print its output verbatim.
The server is detached from the session; only `stop` ends it.
After `claude plugin update`, a running server restarts itself onto the new user-scope install
within 30 s, keeping its URL; open pages reload.

```bash
"${CLAUDE_PLUGIN_ROOT}/scripts/fsa-dashboard" ${ARGUMENTS:-status}
```

Valid arguments: `start` (prints the URL), `stop`, `status` (URL or "not running").
Any other argument is refused; do not pass `serve` or `state`.

The Office view draws one company building with an office per department (CTO, Testers Team, DevOps, VOIP
Engineering, Network Engineers, Platform / Agents, Fullstack Engineers, and General for no match) and a Break Room.
A session (with its workers) joins the first department whose keyword starts a word in its name, branch or repository;
override the departments in `~/.config/fullstack-agents/teams.json` (or `FSA_TEAMS`) as
`[{"name": "DevOps", "match": ["deploy", "docker"]}]`. Working and waiting agents sit at a running computer;
idle and sleeping agents leave an empty desk and play table tennis or drink coffee in the Break Room.

The session Information view includes a **Tasks** section when the lead registers a task
Markdown file with `scripts/fsa-task`. It updates from that file and links to its source;
see the task-flow skill task-tracking reference.

The Agents view lists orchestrators in a left sidebar and as cards (stage, branch, plan, workers,
cost, context); clicking one opens its details beside the cards. Fleet tiles cover sessions,
waiting, workers, context blowouts, Claude and Codex plan usage, Grok spend and tokens per minute; the navbar
holds Activity, the Wall mode switch and the theme. Each card shows its context fill, compactions (`N×`) and estimated cost, and a square per worker
coloured by model. History lists the last 48 hours of sessions with tokens and cost. Press `w`
for wall mode. Costs are estimates from transcript token counts and a price table; override it
in `~/.config/fullstack-agents/prices.json` (or `FSA_PRICES`) as
`{"model-prefix": {"input": $/MTok, "output": $/MTok, "cache_read": $/MTok, "window": tokens}}`.
Common secret patterns (API keys, bearer tokens, JWTs, private keys, URL passwords, password and
token fields) are redacted from JSON and text responses; the live terminal is not.
Plan tiles show subscription usage per window (5 h, week): Claude from the signed-in account's usage
endpoint (the token stays on the server, polled at most once a minute), Codex from its newest
rollout's rate limits and credit balance; the Grok tile shows today's and 7-day tokens and
API-equivalent cost from opencode's database, since xAI reports no plan limits. `scripts/fsa-usage` prints the current session's context fill, estimated
cost and both plans' usage.

## Accounts and HTTPS

Use the following commands directly in a terminal on the dashboard host. Keep the
printed start/status URL private. Anyone holding its token has full admin access.
Teammates use **Share link** or https://smhucm.andalusiagroup.net:8766/ with no query string.

Prefer direct TLS on 8766. It leaves the existing andalusia-assist nginx on 80/443 alone.
Before exposing the listener, change the bootstrap administrator password locally with
`fsa-dashboard user passwd adel`. The initial username and password are both `adel`.
Only a direct loopback connection can use the default. Remote password logins
remain disabled until the default changes. Token access bypasses this step.

```sh
fsa-dashboard tls set --cert /home/adel/workspace/ucm/docker/nginx/ssl/cert.pem --key /home/adel/workspace/ucm/docker/nginx/ssl/key.pem
fsa-dashboard stop
fsa-dashboard start
```

The host account must be able to read the certificate chain and key. The settings file
`~/.local/state/fsa-dashboard/tls.json` contains only paths. Both
`FSA_DASHBOARD_TLS_CERT` and `FSA_DASHBOARD_TLS_KEY` together take precedence.
Send SIGHUP to the serving PID after certificate renewal. Failed reloads retain
the working context. Without either configuration the listener serves plain HTTP.
Use HTTPS explicitly on a TLS listener. Plain HTTP does not redirect on this port.
Keep unencrypted traffic on a protected network.

Admins can open **Users** to create Limited or Admin accounts, issue a one-time
password, disable or remove an account. Reset also re-enables a disabled account.
Deliver the temporary password privately. A password login must replace it before
viewing data. Limited accounts can read board transcripts and history. Document,
file, reply preview and diff endpoints require admin access. Only give accounts to people trusted to see repository content.
Admin accounts can operate terminals and control the host.

```sh
fsa-dashboard user add sadek
fsa-dashboard user add operator --role admin
fsa-dashboard user list
fsa-dashboard user passwd sadek
fsa-dashboard user role sadek limited
fsa-dashboard user remove sadek
```

CLI password changes preserve disabled status. The last enabled admin cannot be
disabled, removed or demoted. Passwords entered through the CLI are permanent. The private account file is
`~/.local/state/fsa-dashboard/users.json`. Password sessions expire after eight
idle hours or seven days total and on server restart. Changes to credentials or
roles revoke existing sessions. Logout clears this browser's cookies. Token links create browser
sessions with the same time limits. Account changes invalidate all token-link
sessions. The shared machine credential remains valid until rotated.
Run `fsa-dashboard rotate-token` in the repository to rotate it without a restart.
Retrieve the replacement link with `fsa-dashboard status`.
Update linked hosts and scripts with the new token. Re-link dashboard nodes using the HTTPS token URL when switching to TLS. Legacy HTTP clients must
use HTTPS and trust the certificate when connecting directly to a TLS listener.

### Optional reverse proxy on 443

If port 443 is required, use the existing `andalusia-assist-nginx` container.
Include `deploy/nginx/smhucm.andalusiagroup.net.conf` in its nginx http context
as a separate conf.d file alongside the rendered assist site. Adjust the certificate
directives to the container's read-only certificate mounts. Map
`host.docker.internal:host-gateway` in the container's extra_hosts. For host-native
nginx replace that upstream with `127.0.0.1:8766`. Run the dashboard in HTTP mode,
restrict 8766 to the proxy, and set `FSA_DASHBOARD_TRUSTED_PROXIES` to the actual
proxy source IP seen by the dashboard (comma-separated exact IPs, none trusted by default). The proxy must overwrite forwarded headers and preserve Host.
Validate with nginx -t before a separately authorized reload. The teammate URL
for this optional topology is https://smhucm.andalusiagroup.net/.
