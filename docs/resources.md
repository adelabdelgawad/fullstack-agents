# Resource lifecycle and disk awareness

FSA remembers what its sessions create on a host (worktrees, branches, clones, containers, images, volumes, networks, Compose
stacks, databases, background processes, large artifacts), reviews it before a task ends, and removes only what the user
approved. Claude and Codex share one inventory; T3 stays the owner of threads and of the worktrees it made.

## What happens in a task

1. **Before a command.** The `PreToolUse` hook both editions already run reads the command. If it names a resource, the hook
   checks whether that exact object exists and stores the attempt. Ordinary commands cause no lookup.
2. **After it.** The transcript's own result and a new look decide: absent before, named by the command, a command that certainly ran and succeeded, and there now means
   *created*. Anything else is *pre-existing* or *found*. Time never proves ownership. What a script made is found by comparing
   with a snapshot taken before the session's first script or resource command, and stays unproven. So does a step behind a condition,
   in the background, in `$(...)`, with a muted error, or whose output goes into a pipe.
3. **Before the end.** The `Stop` hook asks for `fsa-resource review` while resources are unreviewed or the report has not reached
   the user. It gives up after two refusals in one turn, says so openly, and asks again in the next finishing turn.
   The report goes into the reply unchanged, with every reason and every decision line: a shortened or altered one counts as not shown.
4. **The user decides** with one of the lines the report prints, as the whole message, within 24 hours and on the newest shown
   review. Nothing else counts, not `yes`, `1` or a question. A later message that mentions `RV12` without a plain decision, such as
   "do not approve RV12", suspends the approval.

| Line | Effect |
|---|---|
| `Approve RV12` / `Approve RV12 RS3 RS7.stop` | The recommended ones, or only those named |
| `Keep RV12 [RS..]` | Kept; asked again only when the resource changes |
| `Defer RV12 [RS..]` | Decided later; `Approve RV12` alone never includes it. Offered again on request, when the disk gets tighter, or once when the session's task ledger has no open deliverable |
| `Confirm RV12 RS9` | It belongs to this work and may go in spite of the doubts shown for it; removes nothing. Holds for that very object and those doubts |
| `Adopt <session>` | Allows `fsa-resource adopt` to take over from that ended session |
| `Revoke RV12` | Withdraws an unused approval |

5. **Cleanup.** `fsa-resource answer RV12` reads the decision from the user's own messages, `cleanup RV12` spends it once. Each resource
   is inspected again and compared with what was approved; a difference, a new user or a new process leaves it alone. Users go
   before what they use; a failure stops only what depends on it. No force flag is used anywhere.

## Commands

`scripts/fsa-resource` (Codex: `python3 scripts/fsa-resource` in the bundle): `preflight`, `review [--deferred]`, `set`, `list`, `track`,
`deferred`, `answer`, `cleanup`, `revoke`, `adopt SESSION` (take over from an ended standalone session of the same project, after the user's own `Adopt <session>`), `health`,
`repair`. Workers and subagents may not decide, clean up, adopt or repair.

## Recommendations

`REMOVE` needs all of: proven or confirmed ownership, a declared temporary purpose, no other user, no data or work that would be lost,
and a complete inspection. Otherwise `KEEP`, `SHARED`, `REQUIRED FOR ROLLBACK` or `INVESTIGATE`. Another session's resource inside a
directory holds the directory as well.

- **Kept:** unsaved or unpublished work, data files in a path or in a container's writable layer.
- **Doubts.** Each makes it `INVESTIGATE`, and only the user's `Confirm` of exactly that doubt lifts it: contents FSA cannot read (Redis,
  MySQL, MongoDB, any volume with content that no running PostgreSQL server lists), other files a container wrote, tables in a default
  database, a worker whose state is unknown, unreadable T3 records, a repaired inventory, and every reason the report calls `INCOMPLETE`.
- **Rebuildable** ignored directories do not count as work: `node_modules`, `target`, `venv`, `.next` and `coverage` with their tool's own
  mark, `dist`, `build` and `out` only when they hold compiled files. A data file inside is a loss in all of them, except one that came with an
  installed package. In an ordinary directory a data file is a doubt.

## Refused directly

Removal of an existing container, image, volume, network, stack, database, worktree, checkout or tracked path or branch, from any
session and without exception; every `prune`; pathless `git clean`, also without `-f`; a recursive removal whose target
cannot be known from the command; a Compose command that would make a container anew
while it holds files outside its volumes (an ordinary `up` counts only when the configuration or the image changed); emptying a package cache. No environment variable opens this. Still free:
`docker run --rm`, `docker rm -f name` when no such container exists, ordinary untracked files, `git clean` with a path that holds nothing tracked here,
and replacing a tracked dependency or Cargo folder (never a checkout) in the command that recreates it.

## Disk levels

Measured per filesystem when an expensive command is about to write there. `WARN` (65% used or under 100 GiB free) adds one note.
`STOP` (75% used or under 50 GiB free) refuses what would fill that filesystem (image builds and pulls, worktrees, clones, builds, installs,
dumps, copies over 1 GiB) and nothing else. The limits are `KC_AGENT_DISK_{WARN,STOP}_{PERCENT,FREE_GIB}`, shared with the host's
own guards and set by the user, never by an agent. FSA deletes nothing because of a level.

## When something fails

Tracking that fails never stops ordinary work; the gap is journalled, replayed later and shown as `INCOMPLETE`. A removal that
cannot be checked is refused. A damaged or missing inventory is never replaced silently: `fsa-resource repair` keeps the old file, and old
rows then recommend nothing without a new proof.

State: `~/.local/state/fullstack-agents/resources/` (SQLite, no credentials, bounded: closed rows are pruned, active ones never).

## Limits

- A hook sees the command line, not what a script does inside. A script can still remove anything the user account can.
- The Codex hook protects only after the user approved it in `/hooks` ([codex.md](codex.md)), and a command runs if Codex stops the hook at its time limit.
- `git worktree remove` deletes ignored files. They are part of what is compared right before the removal, but a file written in the
  last milliseconds is not seen.
- A step behind a condition is read as if it ran: after `if [ -d x ]; then cd x; fi; rm -rf y`, only `x/y` is looked at.
- Code inside a script file and aliases in a git configuration file are not seen by the command hook.
- Compose is asked with its files as they are before the command. A step that rewrites `compose.yml` or `.env` and an `up` on the same line are not
  seen together: run them as two commands.
- What `find -exec` or `xargs` creates is recorded as unproven, because either may run nothing and still succeed.
- Of a single file over 256 MB only samples are read; its change time decides the rest.
- Use is noticed from commands. Editor tools and files that are only read do not make a session a user of a checkout.
- The comparison at the end of work runs only when the session ran script-like or creating commands.
- Logs, lock and cache files, package folders and a changed file in `/etc` do not count as files a container wrote.
- A volume has no identity that Docker can remove by, so its name and age are asked again right before; the gap to the command remains.
  Any change of its size after the approval asks for a new review. A change that keeps the size is noticed only for PostgreSQL, whose
  running server tells its next transaction.
- A session that once used a shared resource stays listed as a user until its row is closed: FSA then keeps too much, never too little.
- An attempt without a result for 6 hours counts as unproven. A project-local Codex installation cannot be verified.
- A remote Docker host is never inspected, so removals and forced recreation there are refused. An ordinary `up` there passes unchecked.
