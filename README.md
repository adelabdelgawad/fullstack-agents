# Fullstack Agents

A plugin for Claude Code that makes the AI work like a careful senior engineer. **One lead owns every
task**: it finds the cause, plans, checks the work and gives the answer. It is built for web apps with
Python (FastAPI) or Rust (Axum) backends and a Next.js frontend. A few hooks protect deploys, risky paths and
shared work; the rest is guidance.

## Install

You need Claude Code, Python 3.11 or newer, Git and Bash. Inside Claude Code, run:

```text
/plugin marketplace add https://github.com/adelabdelgawad/fullstack-agents
/plugin install fullstack-agents
```

Start a new session after installing or updating. To update later, run these in a terminal:

```bash
claude plugin marketplace update fullstack-agents
claude plugin update fullstack-agents@fullstack-agents
```

There is also a separate edition in which Codex is the lead: see [Codex setup](docs/codex.md).

## Try it

Open a project and ask in plain words, in English or Arabic:

```text
add a "deleted" flag to products and hide deleted products from the list
the campaigns page takes 4 seconds to open, find out why
/review security src/api/
```

## How it works

1. **One lead is responsible.** It can hand out work, but never the thinking or the final decision.
2. **Helpers give facts, not answers.** The lead checks each fact against the real code before using it,
   and reads test results itself.
3. **Cheapest tool first.** A plain search comes before any AI helper.
4. **Know-how before code.** Each request is matched to the right guides, and code edits are refused
   until those guides are read.
5. **Your rules win.** Your instruction comes first, then the project's `CLAUDE.md` and `AGENTS.md`,
   then this plugin.

The lead sizes each task and uses only the steps it needs:

| Size | When | What happens |
|------|------|--------------|
| **Simple** | Questions, lookups, reports, document edits | Answer from evidence, no paperwork |
| **Medium** | One small change with no risky files | One-line plan, direct edit, focused tests, the lead reviews its own change |
| **Complex** | Several parts, risky files, database changes, production work | Written plan, saved task list, helpers for separate parts, independent review |

Only tests related to the change are run. A command that runs a whole test suite is refused unless you
ask for it. If a fix fails twice, the lead goes back to the root cause and changes the approach.

## Helpers

| Helper | Job |
|--------|-----|
| Fact finder | Reads a given list of files and returns a table of facts |
| Web researcher | Reads public web sources only and returns facts with links |
| Test runner | Runs exact commands and saves the full logs |
| Diff reviewer | Reviews one change or plan for security, UX, code or plan problems |
| Implementer | Writes code from a strict brief that lists the files it may change |

- Outside T3 Code, the implementer is Codex by default, which needs the Codex CLI. To use Claude
  instead, run `/fullstack-agents:implementer claude`.
- `/fullstack-agents:review` checks quality, security, performance or project patterns.

More: [Agents](docs/agents.md) · [Commands](docs/commands.md)

## Hard investigations

Some problems need more than a quick look: the problem came back, it hurts real users, the numbers say
everything is fine, a fix did not hold, or you disagree with an earlier conclusion. The lead then
follows a stricter procedure:

- It checks earlier reports and fixes, and treats old conclusions as claims to test.
- It follows the whole path from the source to the person affected.
- It asks whether each number would really change if the problem were real. Healthy metrics alone cannot
  close the case.
- If an earlier conclusion failed, a fresh helper investigates without being told that conclusion.
- It ends with one of five clear outcomes and says what was not measured.

## Holds and approvals

Say "don't deploy" or `متنشرش`, and the lead records a deploy hold in your own words. Holds, pauses and
approvals are read in English, formal Arabic, Egyptian Arabic and mixed text.

- **Only you can end a hold**, with one plain message such as `deploy now` or `انشر الآن`.
- A question, a condition, a quotation or "someone told me to" never ends it.
- The check is strict on purpose. An unusual go-ahead is refused, and the lead asks for one plain line.
- An Arabic message that may restrict a release but is not clearly understood is passed to the lead to
  judge. That warning does not block a deploy by itself.

**To block deploy commands, the project must name them** with `deploy_regex` (see
[Project settings](#project-settings)). Without it, the hold is recorded but no command is stopped. In
the Codex edition, hooks do not detect a hold or block a deploy.

## What the hooks enforce

| Always on | After you add project settings |
|-----------|--------------------------------|
| Refuse whole test suites you did not ask for | Protect risky paths from the lead's edits and shell writes |
| Keep the lead away from files a running implementer owns | Block deploys during a hold, or while another session deploys |
| Refuse removing containers, volumes, databases, worktrees and the like without your approval | |
| Refuse large builds, pulls and clones onto a nearly full disk | |
| Warn before commands that destroy data | |

No hook forces a guide, limits file or read size, lints on each edit or calls a model. The Codex edition enforces
neither of the two right-hand protections. Its removal and disk checks work only after you approve its hooks in `/hooks`.

Outside T3 Code, a hook also stops the lead from ending its turn while saved tasks are still open and
nothing explains the wait.

These hooks guard against mistakes. They are not a security boundary.

## Cleaning up after a task

The plugin remembers the worktrees, containers, volumes, databases, images and large files its sessions create. Before the
work ends, it lists them with what each is for and whether it can go. Nothing is removed until you answer with a line such as
`Approve RV12`; `yes` is not enough. What it cannot prove or read, it keeps and says why.
[How it decides](docs/resources.md)

## Long tasks

Bigger tasks keep a saved task list with evidence, so work continues after a restart or a shortened
conversation. At about 200,000 tokens the lead hands a long task to a fresh conversation. This is always
on. In T3 Code it saves its progress and continues by itself in the same thread. Elsewhere you approve a
short note, and the new conversation continues from there. A deploy hold stays active across the handover.

A question for you pauses only the task it belongs to. Independent work continues.

## With T3 Code

In T3 Code, T3 starts the helpers and controls waiting. The plugin keeps the
engineering rules, holds, evidence and reviews. When you have not chosen a model, a routing table
suggests one per kind of task. Type `fsa status` in the chat to see it, or change it:

```text
fsa set session test sonnet
fsa set project code astra
fsa reset session test
```

## Project settings

Everything works without settings. To turn on the extra checks, add `.claude/fsa-team.conf` to the
project:

```ini
carve_outs=*migrations/* services/payments/*
deploy_regex=scripts/deploy\.sh|docker compose .* up
```

| Setting | Meaning |
|---------|---------|
| `carve_outs` | Protected paths the lead must not edit or write by shell |
| `deploy_regex` | Which commands count as a deploy |

`test_scope=off` allows whole test suites. `destructive_guard=block` refuses destructive commands
instead of only warning.

## What it knows

| Area | Topics |
|------|--------|
| Python | FastAPI, SQLAlchemy, Pydantic, Celery, scheduled jobs, WebSockets |
| Rust | Axum, SQLx, Tokio, service structure, testing |
| Frontend | Next.js, React, data tables, data fetching |
| Servers and data | Docker, Nginx, PostgreSQL, safe changes to live data |
| Other | Debugging, call audio in the browser, moving an app to another framework, disk cleanup |

There are 34 guides: [full list](docs/skills.md). They load in small pieces to save tokens:
[token efficiency](docs/token-efficiency.md).

## Several sessions on one project

A shared board shows which session works on what. Sessions take turns for deploys, restarts and
database changes. A project can also write its main principles in one short file, a "constitution",
that the lead checks work against.

## Windows

The hooks and scripts run in Git Bash. Install one extra package so the plugin can see running
processes:

```powershell
python -m pip install psutil
```

Windows support has not been tested on a real Windows machine yet. Please report anything that breaks.

## More

[Getting started](docs/getting-started.md) · [Agents](docs/agents.md) · [Commands](docs/commands.md) ·
[Skills](docs/skills.md) · [Resources and disk](docs/resources.md) · [Codex edition](docs/codex.md) · [Release notes](docs/releases)

Author: [Adel Abdelgawad](https://github.com/adelabdelgawad) · License: MIT
