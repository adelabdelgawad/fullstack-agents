# Standalone Codex-led Fullstack Agents

This is a separate edition. Claude's marketplace, `install.sh`, hooks, settings,
agent definitions and dispatcher stay unchanged. Shared Claude skills use the
token-saving entry points described in [token-efficiency.md](token-efficiency.md).

The standalone flow is:

```text
Codex investigates and plans
    → Codex implements directly or with bounded Codex workers
    → Codex validates
    → Claude audits a bounded evidence packet
    → Claude returns issues, evidence and repair scope
    → Codex verifies and fixes the issues
    → affected validation and focused re-audit
    → Codex reports the final result
```

Opus, through Claude, is only the independent bounded read-only auditor. Codex owns investigation, planning, implementation, validation and repairs. Its audit CLI has no tools,
hooks, MCP connections or slash commands. It receives only the saved plan,
explicit changed files, diff and optional supporting line ranges. It cannot
edit the project. The Codex lead owns the conclusion and verifies findings.

## Install

Requires Python 3.11+, Bash, Git and a Codex CLI supporting repo skills, native
agent TOML files and lifecycle hooks. Audits require an authenticated Claude
Code CLI supporting structured output and the options used in `handoff.py`.
Development checks used Codex CLI 0.162.1 and Claude Code 2.1.296; no paid model
call is required for installation or the local test suite.

From this repository:

```bash
bash install-codex.sh /path/to/project --dry-run
bash install-codex.sh /path/to/project
cd /path/to/project
codex
```

Alternatively install the packaged plugin from the Codex marketplace:

```bash
codex plugin marketplace add adelabdelgawad/fullstack-agents
codex plugin add fullstack-agents-codex@fullstack-agents-codex
```

Use either marketplace installation or the project-local installer to avoid
duplicate skills/hooks. Marketplace installation supplies all skills, role
guides, helper scripts and bundled hooks. Project-local installation additionally
places native custom role files in the project's `.codex/agents/`; marketplace
users can pass a bundled role guide to a built-in Codex worker when that custom
role is unavailable. Restart Codex after installing; review hooks with `/hooks`.

Use `/hooks` to inspect and trust the new Codex hooks. Codex requires this trust
for project-local command hooks; the installer does not bypass it. If hooks are
disabled, start with `$fullstack-agents-using-fullstack-agents` to load the flow
explicitly. The session-start hook loads the Codex-specific guide without editing
the application's shared `AGENTS.md` or `CLAUDE.md`.

### Hook approval: the five states

Codex runs a plugin's hooks only after the user approved them, and skips them silently otherwise. Installed is therefore
not the same as protected. `scripts/lib/hook_health.py` (in the Codex bundle: `scripts/hook_health.py`) and the `hooks`
lines of `fsa-host-status` report one state per required hook (`SessionStart`, `UserPromptSubmit`, `PreToolUse`, `Stop`)
for Claude and for Codex separately:

| State | Meaning |
|---|---|
| `inactive` | The plugin or this hook is not installed, or the user switched it off |
| `installed` | It is there, but will not run: Codex has no valid approval, or Claude has the plugin or all hooks disabled |
| `trusted` | It is allowed to run; no run of this version was seen in the last 7 days |
| `executing` | A run of this version in the last 7 days left its heartbeat |
| `degraded` | The last run failed, or some hooks run and others do not |

- The only proof of a run is the heartbeat that the hook itself writes to `~/.local/state/fullstack-agents/hook-health/`
  (harness, event, version, times, error type and place; never a prompt or command). Hooks run from a checkout or a test
  copy write none. A hook started by hand from the installed folder does write one, so do not test that way.
- Codex trust is read from Codex itself (`codex app-server`, method `hooks/list`). FSA never writes, copies or grants it.
- Claude Code has no approval step: an enabled plugin may run. The check reads the user-level settings only; a project that
  disables the plugin shows up as missing heartbeats.
- Claude's session start shows one message when protection is missing, once per state and version. Codex cannot report this
  itself, because the hook that would do it is the one that does not run.

### What an untrusted hook costs

Without approval a Codex session still has the skills, but not:

- the lead guide and the project's `engineering-conventions` policy at session start (a worker started by
  `scripts/worker.py` gets the policy in its prompt instead, hooks or not);
- prompt recording, so a hold or request the user types is not captured in the coordination log;
- the routing, context and disk notes, and the `Stop` guard;
- the `PreToolUse` guard, which refuses a shell command that removes a container, volume, database, worktree or other lasting
  resource without the user's approval. It covers direct calls and calls from code mode, for leads and workers.

Even when approved, that guard is the only shell check in the Codex edition: deploy holds and protected paths must still
reach Codex as text. If the hook cannot run its check, it refuses removals and lets other commands pass. If Codex itself
stops the hook at its 30 second limit, the command runs.

### Why an approval is lost

Codex 0.180.0 stores two hashes for each plugin hook and needs both to match: `trusted_hash`, the hook's definition (event,
matcher, command text, timeout, status message), and `trusted_content_hash`, **every file of the plugin folder**, names and
contents. It checks the files again each time a hook runs. Measured in an isolated home
([evidence](tasks/codex-hook-trust/README.md)):

| Change | Approval |
|---|---|
| Folder named after another version, file times, `__pycache__` | kept |
| The version in `plugin.json`, `inventory.json`, a skill text, any script, formatting of `hooks.json` | lost for all hooks |
| One hook's command, timeout or matcher | lost for all hooks |

Losing the approval after changed hook code is the protection working. Losing it for a new version number was needless: of
the 173 release steps from 3.60.5 to 3.137.2, 123 changed nothing in the Codex bundle except the version and the inventory.
The build now avoids that. The Codex plugin keeps the version its content was first released with
(`integrations/codex/release.json`), and the inventory no longer lists hashes of Claude-only files. So the Codex version can
be older than the Claude version, and a release that leaves it unchanged needs no Codex activation and no approval.

A release that changes any skill, script or guide of the bundle still needs a new approval. Two ways around that exist and
are not used. Hooks in `~/.codex/hooks.json` or in a project are approved by definition only: their approval survives every
update because Codex does not look at the script behind them, so changed code would run without the user knowing. A separate
plugin with only the hook code would be safe, but would have saved just 6 more approvals in those 173 steps.

**The project-local installation (`install-codex.sh`) has exactly that weakness**: its approval covers the command line, not
the script. The health check does not cover it either. Prefer the marketplace plugin.

### After a release: what only the user can do

1. Run `python3 plugins/fullstack-agents/scripts/lib/hook_health.py codex`. If it shows no `installed` line, nothing is needed.
2. Start a new `codex` session in a terminal. It may open with "Hooks need review"; choose `Review hooks`. Otherwise
   type `/hooks`.
3. Look at the Fullstack Agents Codex entries (`SessionStart`, `UserPromptSubmit`, `PreToolUse`, `Stop`), marked new or
   modified. Enter opens an event, `t` approves the selected hook.
   On the first page `t` approves **all** waiting hooks, those of other plugins too.
4. Start a new Codex session, also in T3, send a message and let it run one shell command such as `pwd`.
5. Run the command of step 1 again. Only `codex <version>: executing` means that the protection works. `trusted` means that
   no run was seen yet.

What always reaches Codex, trusted or not: the global `~/.codex/AGENTS.md`, the project's `AGENTS.md`
files (32 KiB in total by default) and the text of the task it is given. So:

- **A rule every Codex session must follow belongs in the project's `AGENTS.md`.** `policy_profile=` alone
  does not deliver it.
- Check the state as the last step of a release ("After a release"). Only the user can grant trust.

A project that relies on `policy_profile=engineering-conventions` for Codex should copy the few rules it needs into
its `AGENTS.md`.

Installation writes only:

- `.codex/fullstack-agents/`: generated standalone bundle and its inventory.
- `.agents/skills/fullstack-agents-*`: discoverable links to bundle skills.
- `.codex/agents/fullstack-agents-*.toml`: native roles inherit your Codex
  model except for the bounded extractor (GPT-6 Luna, low effort); analysis/review roles use a read-only sandbox.
- `.codex/hooks.json`: Codex-only hooks, preserving unrelated existing groups.
- `.codex/config.toml`: a default only when no file exists; existing model,
  permissions, MCP and other configuration are preserved.
- `.codex/.fullstack-agents-install.json`: ownership hashes for safe updates.

The installer preflights collisions before writing. Rerun it to update from the
unchanged engineering sources. It refuses to replace modified adapter files or
unowned conflicting files and does not touch any `.claude` directory. Author
adapter changes in `integrations/codex/`; generated copies are not the source.
For a reviewable build without installing, use:

```bash
python3 integrations/codex/scripts/build.py /tmp/fullstack-codex-bundle
```

The build directory must be empty. Shared engineering skills, references, examples,
helpers and agent roles come from `plugins/fullstack-agents/`; runtime-dependent
skills have explicit Codex overrides. `inventory.json` lists the skills, workflows and roles.
Generated skill entry points carry each skill's rules; longer guides and examples
live in references and are read when their topic comes up. Native role instructions
also point to their guide instead of embedding every example in the agent config.
`plugins/fullstack-agents-codex/` is the checked-in generated release package;
`.agents/plugins/marketplace.json` exposes it without changing the Claude
marketplace. Regenerate the package from adapter/shared sources for releases, with `--record`, which stores the released
version and content in `integrations/codex/release.json`:

```bash
rm -rf plugins/fullstack-agents-codex
python3 integrations/codex/scripts/build.py plugins/fullstack-agents-codex --record
```

## Skills and workflow entry points

Use normal language or the namespaced skills:

```text
$fullstack-agents-generate create a Product CRUD API
$fullstack-agents-review audit the authentication change
$fullstack-agents-analyze map this service's architecture
$fullstack-agents-scaffold create a Rust microservice
$fullstack-agents-debug diagnose the slow table
$fullstack-agents-optimize remove repeated fetch logic
$fullstack-agents-validate check this entity
$fullstack-agents-status show detected services and applicable skills
```

These are Codex skills, not Claude slash commands. `$fullstack-agents-task-flow`
holds the Codex-led flow. Skill-local references resolve beside the skill;
bundle paths resolve inside `.codex/fullstack-agents/`.

## Turn continuity (Stop hook)

A Codex turn ends at the lead's final message and nothing restarts it; finishing
workers do not wake the lead. The bundle's `Stop` hook (`scripts/hook.py stop`,
shared logic in `plugins/fullstack-agents/scripts/lib/stop_guard.py`) reads the
session's registered task ledger. With `pending` or `in_progress` rows it sends
the turn back with the open ids unless the final line is `Waiting on: you - ...`,
`Paused: ...` or `Blocked: ...`, or the reply closes with a question. A user
prompt that asks to stop or pause releases it; every other prompt re-arms it. An
unchanged ledger is sent back at most three times. `FSA_STOP_GUARD=off` disables
it. It runs only while trusted ("What an untrusted hook costs"). Verified on Codex CLI 0.162.1: the hook
receives `session_id`, `cwd` and `last_assistant_message`, and `decision: block`
continues the turn with the reason as the next instruction. The Claude plugin
registers the same guard (`hooks/stop-guard`), where `Waiting on: <background
task>` also releases the turn because task notifications wake Claude.

## Claude launcher (`cc` alias)

Every Claude call the plugins make (Codex audits in `handoff.py`, the Haiku
classifier) runs through the user's `cc` shell
alias, normally `alias cc='claude --dangerously-skip-permissions'`. Scripts do
not see shell aliases and `/usr/bin/cc` is the C compiler, so
`plugins/fullstack-agents/scripts/lib/claude_cli.py` reads the alias from an
interactive `bash -ic 'alias cc'` and runs its expansion. A missing alias (or
one naming a missing binary) is an incomplete audit, a skipped classification,
and a session-start notice telling the lead to ask the user to add it; plain
`claude` is never used as a fallback. Audit and classifier calls pass
`--tools ""`, so the alias's permission bypass has nothing to bypass. The Claude
implementer engine in `codex-task.sh` also launches `cc`. Because
`--dangerously-skip-permissions` overrides `--permission-mode dontAsk` (verified:
an unlisted write succeeded), the `ALLOWED_PATHS` fence is a PreToolUse hook
passed with `--settings` (`scripts/lib/allowed-paths-fence`); hooks and
`--disallowedTools` deny rules still apply under the bypass (verified).

## Bounded Claude audit and repair handoff

Save a concise plan containing files, acceptance criteria and check results.
After implementation and validation, run from the project:

```bash
python3 .codex/fullstack-agents/scripts/handoff.py \
  --root . --plan /tmp/product-plan.md \
  --files app/models/product.py app/routes/products.py \
  --context app/auth.py:20:65
```

`--base HEAD` audits current staged/unstaged changes and explicitly listed
untracked files. For a committed change, pass its pre-change commit as `--base`.
Only listed files are audited; the Codex lead must ensure that the list covers
the completed task. Existing unrelated dirty work should be isolated first.
The tool never silently truncates a large diff: split it into coherent audit
units or explicitly raise the packet limit.

The printed manifest points to `handoff.json`, `repair-brief.md`, the evidence
packet and saved CLI logs. Exit codes are:

| Code | Meaning |
|---|---|
| 0 | Valid PASS with no findings |
| 3 | Valid CHANGES with issues and repair scope |
| 2 | Incomplete audit: CLI/auth/budget failure, invalid result or stale files |

Findings contain `file`, `line`, `severity`, `issue`, `evidence` and
`repair_scope`. Codex reopens the cited source before acting. Scope is proposed
by the auditor, not automatic authorization to expand the user's task. A
repair requiring another path must be surfaced. Rerun the audit after repair
with `--previous /tmp/.../handoff.json`; include only necessary additional
context. Stop after two repair rounds and report unresolved issues.

Default bounds: eight submitted files, eight supporting ranges of at most 120
lines, 32,000 packet characters, twelve findings, a $2 audit ceiling and five
minutes. `--max-files`, `--max-chars`, `--budget`, `--timeout` override these for
one run. Claude defaults to `opus`; use `FSA_CLAUDE_AUDIT_MODEL` or `--model`
to select an available audit model. Codex inherits its configured model.
An incomplete audit is never converted into a pass or silently replaced with
another engine. Cost and usage returned by Claude are saved with the handoff.

## Bounded Codex workers

Native Codex roles are available for authorized delegation. Small changes stay
with the lead; sequential work is the default. A headless alternative is:

```bash
python3 .codex/fullstack-agents/scripts/worker.py implement /tmp/product-brief.md --root .
```

The brief needs `PLAN:` and an `ALLOWED_PATHS:` block with at most eight exact
repository-relative paths, plus task and acceptance criteria. Use `SKILLS:` to
name only needed skills, and include the lead's compact style profile. The
worker is told to read the listed skill files instead of receiving every skill
in its prompt. `investigate` requires a `FILES:` block and uses a read-only
sandbox. Planning remains the lead's job.

Workers cannot spawn nested agents. Implementation inherits Codex settings.
Read-only investigation uses the bounded extractor’s GPT-6 Luna model at low
effort. An explicit `--model` uses the selected model with configured effort.
Keep small searches local and verify evidence on the lead before drawing conclusions. Changed content is compared before and after the run,
including files already dirty and untracked files. An out-of-scope change
returns exit 3 and a manifest; no changes are reverted automatically. This is
post-run scope detection, not a filesystem allowlist. Use isolated worktrees
for concurrent writers. CLI errors or malformed results return exit 2.
Ignored files are compared using metadata (content hashes for explicitly scoped
paths), so ordinary ignored-file writes are detected without hashing every build
artifact. Git HEAD/config/refs changes are also flagged; routine index refreshes
are excluded. This is scope evidence, not a security boundary or a complete audit
of every internal Git file. Audit packets fingerprint changed files, supporting
context, the plan and prior handoff before assembling and after reviewing them.

## Token-saving behavior and validation

- Search before reading; keep file reads and context ranges bounded.
- Default to 200 source lines per read and a three-file direct-edit budget;
  project bindings may refine these. Workers receive example paths for tests.
- Scan each service once and reuse its style profile while in context.
- Load only lane-relevant skills and references, once while in context.
- Write short plans and path-bounded briefs; avoid delegating trivial changes.
- Keep full logs on disk; bring summaries and failing lines into context.
- Batch failures and run affected checks once after fixing them.
- Route prompts locally with a short reminder; no classifier model calls.
- One focused Claude audit for completed work; re-audit only repairs or new
  evidence, with explicit packet, cost and retry limits.

No hook lints an edited file; run the project's checks yourself.

Run project-specific checks from the detected service roots. The helper provides
defaults without fetching missing tools:

```bash
bash .codex/fullstack-agents/scripts/validate.sh python path/to/backend
bash .codex/fullstack-agents/scripts/validate.sh rust path/to/rust-service
bash .codex/fullstack-agents/scripts/validate.sh frontend path/to/frontend
```

The Python helper checks Ruff and mypy, Rust checks formatting/Clippy/tests,
and frontend checks the local TypeScript compiler and the npm lint script.
Use the project's own package manager/scripts when those differ, and run the
affected tests required by the saved plan. Missing checks are not passes.

Hook feedback and instructions do not guarantee that a skill was read or
prevent arbitrary shell writes. Explicit checks and Claude audits remain part
of the completion contract. The original Claude transcript-based pre-edit
gate, team guard and reply classifier are not claimed as ported.

Official runtime references: [skill discovery](https://learn.chatgpt.com/docs/build-skills),
[native agents](https://learn.chatgpt.com/docs/agent-configuration/subagents),
and [hook configuration and trust](https://learn.chatgpt.com/docs/hooks).

## UCM configuration used as a reference

Read-only inspection of `/home/adel/workspace/ucm` found these active inputs:

| Source | Reusable behavior | Treatment in this repository |
|---|---|---|
| `CLAUDE.md`, task-flow bindings | Three-file edit budget, 200-line reads, bounded briefs, cached scans, evidence before conclusions | Adapt portable rules into the Codex guide; keep UCM operational rules in UCM |
| `.claude/settings.json` | Active hooks, plugin registration, Codex implementer selection | Reference only; the standalone Codex installer has its own runtime configuration |
| `.claude/hooks/guard-source-reads.sh` and test | Prevent broad source dumps | Carry the read budget into section-indexed skills and bounded context packets |
| `.claude/hooks/guard-source-writes.sh` and test | Avoid edits that bypass the lead's gate | Use Codex patch tools and audit actual changed content; no claim of a complete shell-write firewall |
| `.claude/hooks/gate-agent-scan.sh` and test | `FILES:` plus `REPORT:` contracts | Enforce both for headless investigative workers |
| `.claude/hooks/gate-codex-implement.sh` and test | Small direct edits, risk carve-outs, live worker ownership | Carry scope/budget into the flow; preserve UCM's project-specific gate in UCM |
| `.claude/hooks/guard-host-resources.sh` and test; `scripts/agent-host-guard.sh` | Host-specific resource limits | Project-local; do not impose production-host rules on all users |
| `scripts/codex-task.sh` | Thin project wrapper around plugin scripts | Existing plugin dispatcher remains unchanged; standalone uses `worker.py` |
| `.claude/codex-result.schema.json` | Structured worker report | Already present in this plugin; standalone carries its own bounded schema |
| `.claude/fsa-team.conf` | UCM deploy lock command matching | Project-local; do not copy UCM deployment commands into generic defaults |

UCM's `scripts/agent-cargo.sh`, `scripts/test-backend.sh`, worktree helpers,
architecture index and ownership docs remain the authoritative project inputs
when working on UCM. In particular, use its guarded test commands rather than
the generic helper against a production database. No UCM file was modified or
copied wholesale into this integration.

The inspected global `/home/adel/.claude/settings.json` registers only a Herdr SessionStart
hook, `/home/adel/.claude/hooks/herdr-agent-state.sh`; this is optional UI/session
integration. No global `.claude/rules` directory was present. Global credentials,
session history and caches were excluded from inspection. UCM's `.archive-tools`
and `.claude/helpers` are not registered by the inspected settings, so they are
not runtime dependencies of this adapter. UCM had no `.codex` directory.
The installed plugin is version 3.49.0 at
`/home/adel/.claude/plugins/cache/fullstack-agents/fullstack-agents/3.49.0`.
Its lead, task-flow, dispatcher and hook configuration matched this repository
before the token-saving skill edits. Neither UCM nor the installed cache was changed.

## Local verification

```bash
python3 -m unittest discover -s tests/codex -v
```

Tests use fake Claude/Codex executables for audit handoffs and scope detection;
they do not spend model tokens. A real authenticated model audit remains a
separate runtime check.

## Explicit workflow progress

Report every transition with the bundle's CLI:

```bash
python3 scripts/phase.py --root ROOT --phase investigate
```

Use `plan`, `implement`, `validate`, and `audit` as the work advances; report
`implement` again for repairs, followed by validation and audit. Report
`complete` only after the work is actually complete. The session defaults to
`CODEX_THREAD_ID`; use `--session ID` when it is absent. Atomic journals live in
`$CODEX_HOME/fsa-flow` (default `~/.codex/fsa-flow`); `--state-dir` overrides this
location.
Phase writes need no user approval. Their bounded history records progress and
never replaces checks, audit evidence, or authorization for commit/deploy.

Workers and bounded audits register their originating `CODEX_THREAD_ID` in private,
atomic `$CODEX_HOME/fsa-flow/runs/<session>/<run_id>.json` records. Missing session
IDs disable registration; telemetry failures are reported without changing the task
result. Records include artifacts, actual worker thread IDs, model (null when unknown),
summary and terminal state. Audit verdicts appear only after handoff validation;
failed or malformed audits remain incomplete.

The phase CLI accepts repeatable `--check TEXT` and `--summary TEXT` to record
lead-reported verification and result text. These are reports, not proof of a
passing check. Omitted fields retain validated evidence for the same session and
cwd; explicit checks replace the list. `investigate` clears prior task evidence.
`--auditor-model MODEL` records selected intent, defaulting to
`FSA_CLAUDE_AUDIT_MODEL` or `opus`; registered audit runs remain authoritative
for the actual model, state and verdict.
