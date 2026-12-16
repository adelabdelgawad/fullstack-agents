# Fullstack Agents

A Claude Code plugin that makes the AI work like a careful senior engineer: **one lead takes
responsibility for every task and follows a fixed workflow**. It is built for web apps with Python
(FastAPI) or Rust (Axum) backends and a Next.js frontend. The rules are not just advice — **the
plugin blocks the AI when it tries to skip a step**. And it is **cheap to run**: expensive thinking
goes only where it is needed.

```bash
/plugin marketplace add https://github.com/adelabdelgawad/fullstack-agents
/plugin install fullstack-agents
```

There is also a version for Codex: see [Codex setup](docs/codex.md).

![The dashboard: every AI session as a live card, with cost, context use and who is waiting on you](docs/images/dashboard-agents.png)

## The rules

1. **One lead is responsible.** The lead finds the cause, makes the plan, checks the work and gives
   the answer. It can hand out work, but never the thinking or the final decision.
2. **Helpers give facts, not answers.** The lead checks every claim against the real code before it
   acts. Test results count only after the lead reads them itself.
3. **Cheapest tool first.** A plain search comes before any AI. Helpers are asked for facts, never
   for opinions.
4. **Know-how before code.** For each request, the plugin picks the right guides. The AI cannot
   edit code until it has read them. Python, Rust and frontend rules never mix.
5. **Plan, build, check.** Small changes the lead makes itself. Bigger ones go to a helper with a
   strict written job. The lead reviews the whole change once, after the tests pass. If a fix fails
   twice, it stops and reports.
6. **Your project's rules win.** Each project can set its own rules, and they always come first.
7. **Safe with other sessions.** Several AI sessions can share one project without stepping on
   each other. If you say "do not deploy", nothing deploys until you say so.

## The workflow

Common single English questions such as “How does the dashboard work?” stay in the request
history and skip manual classification. Mixed prompts, commands and follow-ups flagged as
mid-turn still use the usual checks.

| Path | When | What happens |
|------|------|--------------|
| **Short** | Questions, research, small safe fixes | Read the right guide, fix, check, review the change |
| **Full** | Bigger work, risky files, database changes, releases | Written plan (reviewed when risky), task list, helpers working in parallel, full test run, one final review |

## Helpers

The lead hands out **work, never the thinking**. Each helper gets a narrow job and returns a short
list of facts. The lead checks those facts before it uses them.

```text
Lead (strongest model) ── finds the cause · plans · reviews · decides
 │
 ├─ fact finder    (smallest model)  reads given files    → short list of facts
 ├─ web researcher (mid model)       public docs only     → facts with links
 ├─ test runner    (mid model)       runs the tests       → full results saved for the lead
 ├─ reviewer       (mid model)       security · UX · code · plan → list of problems
 └─ implementer    (mid model, or Codex / Grok on request)
                                     strict job, allowed files only → the code change
 │
 └─► Lead checks every fact, reads the change and the test results, then decides
```

- **A clear job**: each implementer gets the goal, the plan, the exact files it may touch, and the
  checks that prove it is done.
- **A fence**: the implementer cannot change files outside its list. The lead does not touch those
  files while the implementer works.
- **In parallel**: jobs that touch different files run at the same time.
- **No blind trust**: "finished" is not "accepted". The lead reviews every change. After two failed
  fixes it stops and reports.
- **Code review on demand**: `/review` runs four review agents — quality, patterns, performance and
  security.
- **Watch live**: say "use herdr" to see each helper work in its own window.

More: [Agents](docs/agents.md).

## Long tasks do not lose their way

AI conversations get slow and forgetful when they grow too long. Before that happens, the plugin
hands the task to a fresh conversation with nothing lost.

```text
 conversation gets too long  ──►  lead saves progress     ──►  short hand-over note
                                  (task list + evidence)       goal · done · next step
                                                                        │
 fresh conversation loads the note  ◄──  you approve (or it is approved for you)
 → same task list, same checks, continues where it stopped
```

- **At the right moment**: after a big investigation, it can hand over as soon as the plan is
  ready, so the building starts with a clean slate.
- **Never mid-job**: it waits until no helper or test is still running.
- **Your instructions carry over**: a "do not deploy" stays in force in the new conversation.
- **Survives restarts**: after a restart or a shortened conversation, the task list comes back.

## The dashboard

Use the view menu at the top left to switch between CTO, Agents, Herdr, History and Office.
Choose **CTO** to plan and delegate work on the selected host. Choose **Agents** to work directly with a session.
Open **Options** for favourites, activity, host management and wall mode. **Show summary**
expands the usage cards. Saved visibility preferences carry over.

Open **CTO → Decisions** or **Agents → Decisions** to review waiting sessions, consult Codex and Claude Opus together, answer CTO questions and inspect reported evidence. The [CLI and dashboard guide](docs/CTO_DECISIONS.md) covers the same workflow from a terminal.

Type `/dashboard` to open one page that shows every AI session on your machine.

- **One card per session**: what it is doing, its stage, its cost, how full its memory is, and a
  clear **Respond** button when it waits on you.
- **Top strip**: sessions running, sessions waiting on you, helpers at work, and how much of each
  plan (Claude, Codex, Grok) is used.
- **Live activity feed**: every start, finish and question, newest first.

### Best with Herdr

[Herdr](https://github.com/ogulcancelik/herdr) runs many AI sessions side by side in one terminal.
The dashboard is built for it: open any card and the **Terminal** tab shows that session's real,
live terminal in the browser. You can read it, type into it and answer it from the same page — no
switching windows. The **Herdr** view opens your whole Herdr workspace in the browser, so you can
watch and drive every session from any machine on your network.

![A card opened on its Terminal tab: the session's live Herdr terminal inside the dashboard](docs/images/dashboard-herdr-terminal.png)

### Linked hosts

**+ Host** in the header links another machine's dashboard: paste its full URL (`http://<ip>:<port>/?t=<token>`). The
host picker then switches the whole page to that machine, the **Office** keeps one CTO with an
office per host beside him ("Local host", then each linked host), and a new session asks which host and which workspace (an existing one, or a folder you pick
on that host). The token is kept only on your machine, in `~/.config/fullstack-agents/nodes.json`;
the browser never sees it. Links use plain HTTP, so use them on a trusted network or over an SSH
tunnel or VPN.

## A task list you can see

Bigger tasks keep a written task list, one line per piece of work. It shows on the dashboard, it
moves to the new conversation at a hand-over, and **the AI cannot just stop while items are still
open** — it must finish them or say what it is waiting for.

## It saves money

Every step re-reads the whole conversation, so the plugin keeps the conversation small and gives
each job to the cheapest model that can do it.

| How | Result |
|-----|--------|
| **Guides load in small pieces** | Only a short summary loads first; details load when needed. The ten largest guides load **83% less text** at the start |
| **The right model for each job** | The strongest model only thinks and decides; fact finding, tests, reviews and coding go to cheaper models |
| **Search before AI** | Plain search tools answer what they can; helpers return short lists, not whole files |
| **Short path by default** | Small jobs skip the paperwork |
| **Only what matters** | Long files and test logs stay on disk; only the important lines enter the conversation |
| **Fresh start before overload** | Long tasks move to a clean conversation instead of an overloaded one |

More: [Token efficiency](docs/token-efficiency.md).

## The rules are enforced

| The plugin stops the AI from... |
|---------------------------------|
| Editing code before it read the right guides |
| Changing more files by hand than the project allows, or touching off-limit files |
| Editing files a helper is still working on |
| Reading huge files whole, or sending a helper out without a clear list of files and questions |
| Leaving style errors behind (Python and Rust code is checked after every edit) |
| Stopping while the task list still has open items |
| Deploying after you said "do not deploy", or while another session is deploying |
| Running out of room in a long conversation without saving its progress |

## Safe for teams

- A **shared board** shows which session works on what. Sessions take turns for releases, restarts
  and database changes, and a deploy is blocked while another session is deploying.
- Each session works on **its own copy of the code**, or follows the project's own branch rules.
- A project can write down its **main principles** in one short file (a "constitution"); the plugin
  checks work against it.

### On Windows

The task list, team board, file locks and dashboard also run on native Windows (Python 3.11 or newer). Linux
needs nothing extra; Windows needs one package to read running processes, and a second, optional one for the
**Herdr** view:

```powershell
python -m pip install psutil      # required: session and process discovery
python -m pip install pywinpty    # optional: the Herdr view (without it the view shows this install line)
```

Start the dashboard with `python <plugin>\scripts\fsa-dashboard start` (or `serve` to keep it in the window).
The **Console** works with Herdr's Windows beta and needs no extra package. Hooks and dispatch scripts still run
in Git Bash, which Claude Code on Windows already requires. Windows support is new and has not yet been tested
on a real Windows machine; please report anything that breaks.

## Try it

Open a project and ask in plain words:

```text
add a "deleted" flag to products and hide deleted products from the list
the campaigns page takes 4 seconds to open, find out why
/review security src/api/
```

`/dashboard` opens a live view of every AI session and helper on your machine.

## What it knows

| Area | Tools |
|------|-------|
| Python | FastAPI, SQLAlchemy, Pydantic, Celery |
| Rust | Axum, SQLx, Tokio |
| Frontend | Next.js, React, TanStack Table, Tailwind |
| Servers | Docker, PostgreSQL, Redis, Nginx |

Plus debugging, moving an app to a new framework, safe changes to live data and browser call audio —
33 guides in all: [full list](docs/skills.md).

## More

[Getting started](docs/getting-started.md) · [Agents](docs/agents.md) · [Commands](docs/commands.md) ·
[Skills](docs/skills.md) · [Token efficiency](docs/token-efficiency.md)

Author: [Adel Abdelgawad](https://github.com/adelabdelgawad) · License: MIT
